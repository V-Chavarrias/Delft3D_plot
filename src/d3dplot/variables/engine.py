# SPDX-License-Identifier: GPL-3.0-or-later
"""Resolve and compute model quantities from one checked map output."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Sequence
from importlib import import_module
from importlib.metadata import entry_points
from typing import Any, NoReturn, Protocol

from d3dplot.simulation.map_reader import MapReaderError
from d3dplot.simulation.time_axis import TimeEntry
from d3dplot.validate.report import ValidationIssue
from d3dplot.variables.context import (
    QuantityContext,
    QuantityContextError,
    QuantityRequest,
)
from d3dplot.variables.geometry import GridGeometryError
from d3dplot.variables.registry import (
    VARIABLE_SPECS,
    SelectionTarget,
    UnknownVariableError,
    VariableKind,
    VariableLocation,
    VariableSpec,
    _build_registry,
    get_variable_spec,
    suggest_variable_names,
)
from d3dplot.variables.sampling import GridSampling, Sampling, SamplingPlan

_Array = Any
np: Any = import_module("numpy")
_logger = logging.getLogger(__name__)
_GRAIN_SIZE_MIXTURE_QUANTITIES = frozenset(
    {
        "mean_grain_size_arithmetic",
        "mean_grain_size_geometric",
        "grain_size_percentile",
    }
)

_VERTICAL_INTERFACES_SPEC = VariableSpec(
    name="vertical_interfaces",
    kind=VariableKind.RAW,
    aliases=(),
    netcdf_candidates=("mesh2d_flowelem_zw",),
    location=VariableLocation.FACE,
    extra_dims=("nInterfaces",),
    units="m",
    label_key="elevation",
)


def stack_bed_interfaces(bed_level: _Array, thickness: _Array) -> _Array:
    """Stack bed layers down from the bed level, shape (faces, layers + 1).

    Layer 0 is the top layer, so interface k is the bed level minus the thickness
    of layers 0 to k-1 (as in the EHY reference for D-Flow FM bed layers).
    """
    bed = np.asarray(bed_level, dtype=np.float64)
    thk = np.asarray(thickness, dtype=np.float64)
    depth = np.concatenate(
        [np.zeros((thk.shape[0], 1)), np.cumsum(thk, axis=1)], axis=1
    )
    return bed[:, np.newaxis] - depth


class QuantityReaderSession(Protocol):
    """Reader protocol shared by grid and one-dimensional quantity sources."""

    @property
    def subrun_index(self) -> int: ...

    def has_variable(self, spec: VariableSpec) -> bool: ...

    def read(
        self,
        spec: VariableSpec,
        *,
        local_index: int,
        corrupt_partitions: Sequence[int],
    ) -> Any: ...


class QuantityEngineError(RuntimeError):
    """A quantity could not be resolved or computed with a stable issue."""

    def __init__(self, issue: ValidationIssue) -> None:
        self.issue = issue
        super().__init__(issue.message)


def grain_size_selection_issue(
    spec: VariableSpec, request: QuantityRequest, *, location: str
) -> ValidationIssue | None:
    """Reject fraction operations on mixture grain-size descriptors."""
    if spec.name not in _GRAIN_SIZE_MIXTURE_QUANTITIES or (
        request.fractions is None and not request.sum_fractions
    ):
        return None
    return ValidationIssue(
        code="V-VAR-003",
        level="error",
        location=location,
        message=(
            f"Quantity {request.requested_name!r} describes the full sediment "
            "mixture and does not support fractions or sum_fractions."
        ),
        hint="Remove the fraction selection and summation; select bed layers instead.",
    )


class QuantityEngine:
    """Build dependency graphs and open one read cache per map output."""

    def __init__(
        self,
        specs: Iterable[VariableSpec] | None = None,
        *,
        load_plugins: bool = True,
    ) -> None:
        registered_specs = tuple(VARIABLE_SPECS if specs is None else specs)
        if specs is None and load_plugins:
            registered_specs += load_quantity_plugins()
        self._by_name, self._by_identifier = _build_registry(registered_specs)
        candidate_counts = Counter(
            candidate
            for spec in registered_specs
            if spec.kind is VariableKind.RAW
            for candidate in spec.netcdf_candidates
        )
        self._shared_candidates = frozenset(
            candidate for candidate, count in candidate_counts.items() if count > 1
        )
        self._sampling_plans: dict[str, SamplingPlan] = {}

    def at_time(
        self,
        map_session: QuantityReaderSession,
        entry: TimeEntry,
        context: QuantityContext,
    ) -> QuantityTimeSession:
        """Create a per-time cache shared by every analysis in the process task."""
        if map_session.subrun_index != entry.subrun:
            raise ValueError(
                "MapReader session and selected time belong to different sub-runs."
            )
        if context.current_time is not None and context.current_time != entry.time:
            raise ValueError(
                "Quantity context time does not match the selected map output."
            )
        return QuantityTimeSession(self, map_session, entry, context)

    def sampling_plan(
        self,
        sampling: Sampling,
        context: QuantityContext,
    ) -> SamplingPlan:
        """Prepare one sampling plan per engine and sampling fingerprint."""
        fingerprint = sampling.fingerprint()
        plan = self._sampling_plans.get(fingerprint)
        if plan is None:
            plan = sampling.prepare(context.grid_geometry, None)
            self._sampling_plans[fingerprint] = plan
        return plan

    def register_sampling_plan(self, sampling: Sampling, plan: SamplingPlan) -> None:
        """Share a plan prepared outside the engine, e.g. loaded from the cache."""
        self._sampling_plans[sampling.fingerprint()] = plan


class QuantityTimeSession:
    """Resolve requests while retaining raw reads for exactly one map output."""

    def __init__(
        self,
        engine: QuantityEngine,
        map_session: QuantityReaderSession,
        entry: TimeEntry,
        context: QuantityContext,
    ) -> None:
        self._engine = engine
        self._map_session = map_session
        self._entry = entry
        self._context = context
        self._raw_cache: dict[str, _Array] = {}
        self._raw_by_candidate: dict[str, tuple[VariableSpec, _Array]] = {}
        self._quantity_cache: dict[
            tuple[str, tuple[object, ...], bool],
            _Array,
        ] = {}
        self.issues: list[ValidationIssue] = []
        self.choices: list[str] = []

    def get(self, request: str | QuantityRequest) -> _Array:
        """Return one quantity, preserving any alias-specific parameters."""
        normalized_request = (
            QuantityRequest(requested_name=request)
            if isinstance(request, str)
            else request
        )
        _logger.info(
            "Starting quantity evaluation: requested=%s; subrun=%d; time_index=%d; "
            "local_index=%d",
            normalized_request.requested_name,
            self._entry.subrun,
            self._entry.time_index,
            self._entry.local_index,
        )
        spec = self.resolve_spec(normalized_request)
        issue = grain_size_selection_issue(
            spec, normalized_request, location=f"sub-run {self._entry.subrun}"
        )
        if issue is not None:
            raise QuantityEngineError(issue)
        if spec.location is VariableLocation.LINE and isinstance(
            normalized_request.sampling, GridSampling
        ):
            raise QuantityEngineError(
                ValidationIssue(
                    code="V-VAR-006",
                    level="error",
                    location=spec.name,
                    message=(
                        f"Quantity {spec.name!r} requires line sampling, but "
                        "GridSampling was requested."
                    ),
                    hint="Use a line sampling plan from a PRF analysis.",
                )
            )
        values = self._compute(
            spec,
            normalized_request,
            chain=(spec.name,),
            apply_selection=True,
        )
        if normalized_request.sum_fractions:
            values = _sum_fractions(values, spec)
        plan = self._engine.sampling_plan(
            normalized_request.sampling,
            self._context,
        )
        values = normalized_request.sampling.apply(values, plan)
        result = np.asarray(values, dtype=np.float64)
        _logger.info(
            "Finished quantity evaluation: requested=%s; resolved=%s; "
            "subrun=%d; time_index=%d; shape=%s",
            normalized_request.requested_name,
            spec.name,
            self._entry.subrun,
            self._entry.time_index,
            result.shape,
        )
        return result

    def resolve_spec(self, request: str | QuantityRequest) -> VariableSpec:
        """Resolve request metadata, including plug-in and present raw quantities."""
        normalized_request = (
            QuantityRequest(requested_name=request)
            if isinstance(request, str)
            else request
        )
        return self._resolve_requested_spec(normalized_request.requested_name)

    def _resolve_requested_spec(self, name: str) -> VariableSpec:
        spec = self._engine._by_identifier.get(name.strip().casefold())
        if spec is not None:
            return spec
        direct = _unregistered_raw_spec(name)
        if self._map_session.has_variable(direct):
            return direct
        raise UnknownVariableError(name, suggest_variable_names(name))

    def _resolve_dependency_spec(
        self,
        name: str,
        parent: VariableSpec,
    ) -> VariableSpec:
        spec = self._engine._by_identifier.get(name.casefold())
        if spec is not None:
            return spec
        return _unregistered_raw_spec(
            name,
            location=parent.location,
            units=parent.units,
            label_key=parent.label_key,
        )

    def _compute(
        self,
        spec: VariableSpec,
        request: QuantityRequest,
        *,
        chain: tuple[str, ...],
        apply_selection: bool,
    ) -> _Array:
        cache_key = (spec.name, request.cache_key, apply_selection)
        cached = self._quantity_cache.get(cache_key)
        if cached is not None:
            _logger.info(
                "Reusing quantity cache: quantity=%s; subrun=%d; time_index=%d",
                spec.name,
                self._entry.subrun,
                self._entry.time_index,
            )
            return cached

        if spec.kind is VariableKind.RAW:
            values = self._read_raw(spec, chain)
            if apply_selection:
                values = _select_values(values, spec, request, self)
        else:
            if spec.compute is None:
                self._raise_missing(
                    chain,
                    spec.name,
                    "No compute callback is registered for this quantity.",
                )
            self._check_requirements(spec, chain)
            input_names = self._resolve_input_names(spec, chain)
            inputs: dict[str, _Array] = {}
            for name in input_names:
                dependency = self._resolve_dependency_spec(name, spec)
                value = self._compute(
                    dependency,
                    request,
                    chain=(*chain, dependency.name),
                    apply_selection=False,
                )
                if apply_selection and spec.selection is SelectionTarget.INPUTS:
                    value = _select_values(value, dependency, request, self)
                inputs[name] = value
            _logger.info(
                "Starting derived quantity computation: quantity=%s; subrun=%d; "
                "time_index=%d",
                spec.name,
                self._entry.subrun,
                self._entry.time_index,
            )
            try:
                values = np.asarray(
                    spec.compute(inputs, self._context, request),
                    dtype=np.float64,
                )
            except QuantityContextError as error:
                self._raise_missing(chain, spec.name, str(error))
            except GridGeometryError as error:
                raise QuantityEngineError(
                    ValidationIssue(
                        code=error.code,
                        level="error",
                        location=f"sub-run {self._entry.subrun}",
                        message=f"{_format_chain(chain)}: {error}",
                        hint=(
                            "Rebuild the inspected grid cache or restore valid "
                            "geometry."
                        ),
                    )
                ) from error
            if values.ndim != 1 + len(spec.extra_dims):
                raise QuantityEngineError(
                    ValidationIssue(
                        code="V-VAR-004",
                        level="error",
                        location=f"sub-run {self._entry.subrun}",
                        message=(
                            f"Computed quantity {_format_chain(chain)} has shape "
                            f"{values.shape}; expected a face axis and "
                            f"{len(spec.extra_dims)} extra dimension(s)."
                        ),
                        hint="Correct the quantity callback or its VariableSpec.",
                    )
                )
            _logger.info(
                "Finished derived quantity computation: quantity=%s; subrun=%d; "
                "time_index=%d; shape=%s",
                spec.name,
                self._entry.subrun,
                self._entry.time_index,
                values.shape,
            )
            if apply_selection and spec.selection is SelectionTarget.OUTPUT:
                values = _select_values(values, spec, request, self)

            if spec.name == "water_level_rate":
                if self._context.elapsed_time_seconds is None:
                    choice = (
                        "water_level_rate has no preceding map output; "
                        "the first result is NaN"
                    )
                elif "mesh2d_s0" in inputs:
                    choice = "water_level_rate used mesh2d_s0 and the map-time interval"
                elif self._context.previous_water_level is not None:
                    choice = (
                        "water_level_rate used the preceding map output's "
                        "mesh2d_s1 and the map-time interval"
                    )
                else:
                    choice = "water_level_rate has no preceding water-level values"
                self.choices.append(choice)

        self._quantity_cache[cache_key] = values
        return values

    def _read_raw(self, spec: VariableSpec, chain: tuple[str, ...]) -> _Array:
        cached = self._raw_cache.get(spec.name)
        if cached is not None:
            _logger.info(
                "Reusing raw variable cache: variable=%s; subrun=%d; time_index=%d",
                spec.name,
                self._entry.subrun,
                self._entry.time_index,
            )
            return cached
        candidate: str | None = None
        select_candidate = getattr(self._map_session, "selected_candidate", None)
        if callable(select_candidate) and any(
            name in self._engine._shared_candidates for name in spec.netcdf_candidates
        ):
            candidate = select_candidate(spec)
            existing = self._raw_by_candidate.get(candidate) if candidate else None
            if existing is not None:
                cached_spec, cached_values = existing
                if (
                    cached_spec.location == spec.location
                    and cached_spec.extra_dims == spec.extra_dims
                    and cached_spec.oriented == spec.oriented
                    and (
                        cached_spec.optional_extra_dims == spec.optional_extra_dims
                        or cached_values.ndim == 1 + len(spec.extra_dims)
                    )
                ):
                    self._raw_cache[spec.name] = cached_values
                    _logger.info(
                        "Reusing raw candidate cache: variable=%s; candidate=%s; "
                        "subrun=%d; time_index=%d",
                        spec.name,
                        candidate,
                        self._entry.subrun,
                        self._entry.time_index,
                    )
                    return cached_values
        _logger.info(
            "Starting raw variable read: variable=%s; subrun=%d; time_index=%d; "
            "local_index=%d",
            spec.name,
            self._entry.subrun,
            self._entry.time_index,
            self._entry.local_index,
        )
        try:
            result = self._map_session.read(
                spec,
                local_index=self._entry.local_index,
                corrupt_partitions=self._entry.corrupt_partitions,
            )
        except MapReaderError as error:
            if error.issue.code != "V-VAR-002":
                raise
            self._raise_missing(chain, spec.name, error.issue.message)
        values = np.asarray(result.values, dtype=np.float64)
        if spec.oriented:
            orientation = result.edge_orientation
            if orientation is None or orientation.shape != (values.shape[0],):
                raise QuantityEngineError(
                    ValidationIssue(
                        code="V-OUT-020",
                        level="error",
                        location=f"sub-run {self._entry.subrun}",
                        message=(
                            f"Directed edge quantity {_format_chain(chain)} has no "
                            "matching global orientation array."
                        ),
                        hint="Rebuild the edge merge plan for the inspected grid.",
                    )
                )
            values = values * orientation.reshape(
                (orientation.size,) + (1,) * (values.ndim - 1)
            )
        self.issues.extend(result.issues)
        self._raw_cache[spec.name] = values
        if candidate is not None:
            self._raw_by_candidate[candidate] = (spec, values)
        _logger.info(
            "Finished raw variable read: variable=%s; subrun=%d; time_index=%d; "
            "shape=%s",
            spec.name,
            self._entry.subrun,
            self._entry.time_index,
            values.shape,
        )
        return values

    def vertical_interfaces(self) -> _Array:
        """Read layer interfaces needed by vertical reductions."""
        return self._read_raw(_VERTICAL_INTERFACES_SPEC, ("vertical_interfaces",))

    def bed_layer_interfaces(self) -> _Array:
        """Read the bed-layer interfaces from the bed level down."""
        bed_level = self._read_raw(get_variable_spec("bed_level"), ("bed_level",))
        thickness = self._read_raw(
            get_variable_spec("layer_thickness"), ("layer_thickness",)
        )
        return stack_bed_interfaces(bed_level, thickness)

    def _resolve_input_names(
        self,
        spec: VariableSpec,
        chain: tuple[str, ...],
    ) -> tuple[str, ...]:
        names = list(spec.inputs)
        if spec.input_alternatives:
            selected = next(
                (
                    alternative
                    for alternative in spec.input_alternatives
                    if all(
                        self._is_available(name, spec, set()) for name in alternative
                    )
                ),
                None,
            )
            if selected is None:
                alternatives = " or ".join(
                    "(" + ", ".join(group) + ")" for group in spec.input_alternatives
                )
                self._raise_missing(
                    chain,
                    spec.name,
                    f"None of the input alternatives are available: {alternatives}.",
                )
            self.choices.append(f"{spec.name} used inputs: {', '.join(selected)}")
            names.extend(selected)
        for optional_name in spec.optional_inputs:
            if self._is_available(optional_name, spec, set()):
                names.append(optional_name)
        for name in spec.inputs:
            if not self._is_available(name, spec, set()):
                self._raise_missing(
                    chain,
                    name,
                    f"Required input {name!r} is not available.",
                )
        return tuple(names)

    def _is_available(
        self,
        name: str,
        parent: VariableSpec,
        visited: set[str],
    ) -> bool:
        if name in visited:
            return False
        visited.add(name)
        dependency = self._resolve_dependency_spec(name, parent)
        if dependency.kind is VariableKind.RAW:
            return self._map_session.has_variable(dependency)
        if dependency.compute is None or not self._has_requirements(dependency):
            return False
        if not all(
            self._is_available(child, dependency, visited.copy())
            for child in dependency.inputs
        ):
            return False
        if dependency.input_alternatives and not any(
            all(
                self._is_available(child, dependency, visited.copy())
                for child in alternative
            )
            for alternative in dependency.input_alternatives
        ):
            return False
        return True

    def _check_requirements(
        self,
        spec: VariableSpec,
        chain: tuple[str, ...],
    ) -> None:
        if not self._has_requirements(spec):
            missing = tuple(
                requirement
                for requirement in spec.requires
                if not self._requirement_available(requirement)
            )
            self._raise_missing(
                chain,
                spec.name,
                "Required model metadata is unavailable: " + ", ".join(missing),
            )

    def _has_requirements(self, spec: VariableSpec) -> bool:
        return all(
            self._requirement_available(requirement) for requirement in spec.requires
        )

    def _requirement_available(self, requirement: str) -> bool:
        context = self._context
        if requirement in ("grid_geometry", "sparse_laplacian_factorization"):
            return context.grid_geometry is not None
        if requirement == "gravity":
            return context.gravity_m_s2 > 0
        if requirement == "water_density":
            return context.water_density_kg_m3 > 0
        if requirement == "dry_depth_m":
            return context.dry_depth_m >= 0
        if requirement == "map_times":
            return context.current_time is not None
        if requirement == "sediment_diameters":
            return bool(context.sediment_diameters_m) and all(
                value is not None for value in context.sediment_diameters_m
            )
        if requirement == "sediment_density":
            return bool(context.sediment_densities_kg_m3) and all(
                value is not None for value in context.sediment_densities_kg_m3
            )
        if requirement == "substance_file":
            return bool(context.decay_rates_s_1)
        if requirement == "decay_rate":
            return bool(context.decay_rates_s_1)
        return False

    def _raise_missing(
        self,
        chain: tuple[str, ...],
        missing_name: str,
        message: str,
    ) -> NoReturn:
        full_chain = chain if chain[-1] == missing_name else (*chain, missing_name)
        raise QuantityEngineError(
            ValidationIssue(
                code="V-VAR-002",
                level="error",
                location=f"sub-run {self._entry.subrun}",
                message=(
                    f"Required quantity dependency {_format_chain(full_chain)} "
                    f"is unavailable: {message}"
                ),
                hint="Restore the required map variable or model input metadata.",
            )
        )


def load_quantity_plugins() -> tuple[VariableSpec, ...]:
    """Load external quantity providers from the ``d3dplot.quantities`` group."""
    loaded_specs: list[VariableSpec] = []
    for entry_point in entry_points(group="d3dplot.quantities"):
        provider = entry_point.load()
        provided = provider() if callable(provider) else provider
        if isinstance(provided, VariableSpec):
            loaded_specs.append(provided)
            continue
        try:
            plugin_specs = tuple(provided)
        except TypeError as error:
            raise TypeError(
                f"Quantity entry point {entry_point.name!r} must return "
                "VariableSpec instances."
            ) from error
        if not all(isinstance(spec, VariableSpec) for spec in plugin_specs):
            raise TypeError(
                f"Quantity entry point {entry_point.name!r} returned a "
                "non-VariableSpec."
            )
        loaded_specs.extend(plugin_specs)
    return tuple(loaded_specs)


def _unregistered_raw_spec(
    name: str,
    *,
    location: VariableLocation = VariableLocation.FACE,
    units: str = "1",
    label_key: str | None = None,
) -> VariableSpec:
    return VariableSpec(
        name=name,
        kind=VariableKind.RAW,
        aliases=(),
        netcdf_candidates=(name,),
        location=location,
        extra_dims=(),
        units=units,
        label_key=label_key or name,
    )


def _select_values(
    values: _Array,
    spec: VariableSpec,
    request: QuantityRequest,
    session: QuantityTimeSession,
) -> _Array:
    result = np.asarray(values, dtype=np.float64)
    for dimension, indices, one_based in (
        ("nSedTot", request.fractions, True),
        ("nBedLayers", request.layers, True),
    ):
        if indices is None or dimension not in spec.extra_dims:
            continue
        axis = 1 + spec.extra_dims.index(dimension)
        selected_indices = np.asarray(indices, dtype=np.int64)
        if one_based:
            selected_indices = selected_indices - 1
        if np.any(selected_indices >= result.shape[axis]):
            raise QuantityEngineError(
                ValidationIssue(
                    code="V-VAR-003",
                    level="error",
                    location=f"sub-run {session._entry.subrun}",
                    message=(
                        f"Requested {dimension} index exceeds the available "
                        f"dimension of size {result.shape[axis]}."
                    ),
                    hint="Choose an in-range fraction or layer index.",
                )
            )
        result = np.take(result, selected_indices, axis=axis)
    if "nLayers" not in spec.extra_dims or request.vertical == "all":
        return result

    layer_axis = 1 + spec.extra_dims.index("nLayers")
    if request.vertical == "top":
        return np.take(result, 0, axis=layer_axis)
    if request.vertical == "bottom":
        return np.take(result, result.shape[layer_axis] - 1, axis=layer_axis)

    interfaces = np.asarray(session.vertical_interfaces(), dtype=np.float64)
    if interfaces.ndim != 2 or interfaces.shape[0] != result.shape[0]:
        raise QuantityEngineError(
            ValidationIssue(
                code="V-VAR-004",
                level="error",
                location=f"sub-run {session._entry.subrun}",
                message=(
                    "Vertical interface coordinates do not match the face/layer "
                    f"shape of {spec.name!r}."
                ),
                hint="Restore mesh2d_flowelem_zw with one interface per layer.",
            )
        )
    if interfaces.shape[1] != result.shape[layer_axis] + 1:
        raise QuantityEngineError(
            ValidationIssue(
                code="V-VAR-004",
                level="error",
                location=f"sub-run {session._entry.subrun}",
                message=(
                    f"Vertical interface count {interfaces.shape[1]} does not "
                    f"match {result.shape[layer_axis]} layers."
                ),
                hint="Use compatible layer and interface dimensions.",
            )
        )
    if request.vertical == "depth_average":
        weights = np.abs(np.diff(interfaces, axis=1))
        if request.z_range is not None:
            low, high = request.z_range
            lower = np.minimum(interfaces[:, :-1], interfaces[:, 1:])
            upper = np.maximum(interfaces[:, :-1], interfaces[:, 1:])
            weights = np.maximum(
                0.0,
                np.minimum(upper, high) - np.maximum(lower, low),
            )
        expanded_weights = weights
        while expanded_weights.ndim < result.ndim:
            expanded_weights = expanded_weights[..., np.newaxis]
        valid = np.isfinite(result) & np.isfinite(expanded_weights)
        weighted = np.where(valid, result * expanded_weights, 0.0)
        denominator = np.sum(
            np.where(valid, expanded_weights, 0.0),
            axis=layer_axis,
        )
        numerator = np.sum(weighted, axis=layer_axis)
        return np.divide(
            numerator,
            denominator,
            out=np.full_like(numerator, np.nan, dtype=np.float64),
            where=denominator > 0,
        )
    if request.vertical == "elevation":
        if request.elevation is None:
            raise QuantityEngineError(
                ValidationIssue(
                    code="V-CFG-001",
                    level="error",
                    location="vertical.elevation",
                    message="An elevation value is required.",
                    hint="Set vertical.elevation to a model elevation.",
                )
            )
        return _interpolate_at_elevation(
            result,
            interfaces,
            layer_axis=layer_axis,
            elevation=request.elevation,
        )
    raise QuantityEngineError(
        ValidationIssue(
            code="V-CFG-001",
            level="error",
            location="vertical",
            message=f"Unsupported vertical selection {request.vertical!r}.",
            hint="Use all, top, bottom, depth_average, or elevation.",
        )
    )


def _interpolate_at_elevation(
    values: _Array,
    interfaces: _Array,
    *,
    layer_axis: int,
    elevation: float,
) -> _Array:
    """Interpolate layer-centred values at one elevation face by face."""
    layer_values = np.moveaxis(np.asarray(values, dtype=np.float64), layer_axis, 1)
    centres = 0.5 * (interfaces[:, :-1] + interfaces[:, 1:])
    result = np.full(
        (layer_values.shape[0], *layer_values.shape[2:]),
        np.nan,
        dtype=np.float64,
    )
    trailing_shape = layer_values.shape[2:]
    columns = int(np.prod(trailing_shape, dtype=np.int64)) if trailing_shape else 1
    flattened = layer_values.reshape(
        layer_values.shape[0], layer_values.shape[1], columns
    )
    flattened_result = result.reshape(result.shape[0], columns)
    for face in range(layer_values.shape[0]):
        valid_z = np.isfinite(centres[face])
        if not np.any(valid_z):
            continue
        z_values = centres[face, valid_z]
        order = np.argsort(z_values)
        z_values = z_values[order]
        if elevation < z_values[0] or elevation > z_values[-1]:
            continue
        for column in range(columns):
            column_values = flattened[face, valid_z, column][order]
            valid_values = np.isfinite(column_values)
            if not np.any(valid_values):
                continue
            z_column = z_values[valid_values]
            values_column = column_values[valid_values]
            if z_column.size == 1:
                flattened_result[face, column] = values_column[0]
            else:
                flattened_result[face, column] = np.interp(
                    elevation,
                    z_column,
                    values_column,
                )
    return result
    return result


def _sum_fractions(
    values: _Array,
    spec: VariableSpec,
) -> _Array:
    if "nSedTot" not in spec.extra_dims:
        return values
    axis = 1 + spec.extra_dims.index("nSedTot")
    return np.sum(values, axis=axis)


def _format_chain(chain: Sequence[str]) -> str:
    return " -> ".join(chain)


__all__ = [
    "QuantityEngine",
    "QuantityEngineError",
    "QuantityTimeSession",
    "load_quantity_plugins",
]
