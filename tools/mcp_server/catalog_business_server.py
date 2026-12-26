"""CI-only MCP adapter for the fixed 44-operation catalogue.

The server registers 43 client-callable tools. Evidence upload registration is
intentionally withheld because its current Core handler requires a trusted,
server-created UploadReceipt capability. This module never changes production
MCP registration or the production allow-list.
"""
from __future__ import annotations

from collections.abc import Mapping
import logging
import uuid

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ConfigDict, ValidationError

from tools.command_layer.core import (
    ActorContext,
    CommandError,
    CommandRequest,
    canonical_uuid_bytes,
)
from tools.command_layer.query import QueryRequest, ReadModel
from tools.mcp_server.operation_dto_contracts import (
    OPERATION_DTO_CONTRACTS,
    OPERATION_ENDPOINTS,
    OPERATION_SURFACES,
    ContributionInputReadDTO,
    InputValueReadDTO,
    EvidenceReadDTO,
    ReviewRecordReadDTO,
    ReviewProcessHistoryItem,
    MeasurementReadDTO,
    ContributionReadDTO,
    ContributionSourceReadDTO,
    ValuationReadDTO,
    LedgerEntryReadDTO,
    BalanceReadDTO,
    DecisionParticipantReadDTO,
    ProjectDecisionReadDTO,
    UUID7,
)
from tools.mcp_server.runtime import create_authenticated_streamable_http_app


logger = logging.getLogger(__name__)
SURFACES = {
    "clm_contribution_lifecycle_ci",
    "agreement_draft_ci",
    "project_decision_ci",
    "labor_compensation_ci",
}


def _actor(ctx: Context) -> ActorContext:
    request_context = getattr(ctx, "request_context", None)
    request = getattr(request_context, "request", None)
    scope = getattr(request, "scope", None)
    state = scope.get("state") if isinstance(scope, dict) else None
    actor = state.get("clm_actor") if isinstance(state, dict) else None
    if not isinstance(actor, ActorContext):
        raise CommandError("FORBIDDEN", "authenticated request actor is unavailable")
    return actor


def _uuid_bytes(value: str) -> bytes:
    try:
        parsed = uuid.UUID(value)
    except (TypeError, ValueError, AttributeError):
        raise CommandError("INVALID_REQUEST", "identifier is invalid") from None
    if parsed.version != 7:
        raise CommandError("INVALID_REQUEST", "identifier must be UUIDv7")
    return canonical_uuid_bytes(parsed.bytes)


def _core_value(value, key=None):
    """Convert only identifier fields; preserve opaque user JSON parameters."""
    if key == "parameters":
        return value
    if isinstance(value, dict):
        return {name: _core_value(item, name) for name, item in value.items()}
    if isinstance(value, list):
        if key == "participants":
            return [_uuid_bytes(item) for item in value]
        return [_core_value(item) for item in value]
    if key and key.endswith("_id") and value is not None:
        return _uuid_bytes(value)
    return value


def _uuid_text(value) -> str:
    if isinstance(value, bytes):
        if len(value) != 16:
            raise CommandError("INTERNAL_ERROR", "Core returned a malformed identifier")
        return str(uuid.UUID(bytes=value))
    if isinstance(value, str):
        try:
            return str(uuid.UUID(value))
        except ValueError:
            try:
                return str(uuid.UUID(hex=value))
            except ValueError:
                pass
    raise CommandError("INTERNAL_ERROR", "Core returned a malformed identifier")


def _read_value(value, key=None):
    if isinstance(value, bytes):
        return _uuid_text(value)
    if isinstance(value, Mapping):
        return {name: _read_value(item, name) for name, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_read_value(item) for item in value]
    if isinstance(value, str) and key and (key == "id" or key.endswith("_id")):
        try:
            return _uuid_text(value)
        except CommandError:
            return value
    return value


def _pick(model, value: Mapping):
    """Apply the model's field allow-list before strict DTO validation."""
    return {name: value[name] for name in model.model_fields if name in value}


def _output(model, fields):
    try:
        return model.model_validate(fields)
    except Exception:
        logger.exception("CI MCP candidate output DTO validation failed")
        raise CommandError("INTERNAL_ERROR", "Core result did not match its fixed output contract") from None


def _command_output(operation: str, result):
    model = OPERATION_DTO_CONTRACTS[operation][1]
    if operation == "contribution_input.create_own":
        fields = {
            "ok": True,
            "contribution_input_id": _uuid_text(result.contribution_input_id),
            "project_participant_id": _uuid_text(result.project_participant_id),
        }
    elif operation == "measurement.record":
        fields = {
            "ok": True,
            "measurement_record_id": _uuid_text(result.measurement_record_id),
            "contribution_input_id": _uuid_text(result.contribution_input_id),
            "method_version_id": _uuid_text(result.method_version_id),
            "supersedes_measurement_record_id": _uuid_text(result.superseded_measurement_record_id)
                if result.superseded_measurement_record_id is not None else None,
        }
    elif operation == "contribution_input.verify":
        fields = {
            "ok": True, "verification_record_id": _uuid_text(result.record_id),
            "contribution_input_id": _uuid_text(result.contribution_input_id),
            "result": result.result_code,
            "supersedes_record_id": _uuid_text(result.superseded_record_id)
                if result.superseded_record_id is not None else None,
        }
    elif operation == "acceptance.decide":
        fields = {
            "ok": True, "acceptance_id": _uuid_text(result.record_id),
            "contribution_input_id": _uuid_text(result.contribution_input_id),
            "decision": result.result_code,
            "supersedes_record_id": _uuid_text(result.superseded_record_id)
                if result.superseded_record_id is not None else None,
        }
    elif operation == "contribution.recognize":
        fields = {
            "ok": True, "contribution_id": _uuid_text(result.contribution_id),
            "source_count": result.source_count,
            "superseded_contribution_id": _uuid_text(result.superseded_contribution_id)
                if result.superseded_contribution_id is not None else None,
            "initial_valuation_id": _uuid_text(result.initial_valuation_id)
                if result.initial_valuation_id is not None else None,
        }
    elif operation == "valuation.create":
        fields = {
            "ok": True, "contribution_valuation_id": _uuid_text(result.contribution_valuation_id),
            "contribution_id": _uuid_text(result.contribution_id),
            "amount": result.amount, "currency_or_unit": result.currency_or_unit,
            "valuation_basis": result.valuation_basis,
            "superseded_valuation_id": _uuid_text(result.superseded_valuation_id)
                if result.superseded_valuation_id is not None else None,
        }
    elif operation == "evidence.attach_own":
        fields = {
            "ok": True,
            "contribution_input_evidence_id": _uuid_text(result.contribution_input_evidence_id),
            "contribution_input_id": _uuid_text(result.contribution_input_id),
            "evidence_id": _uuid_text(result.evidence_id),
        }
    elif operation == "measurement.evidence.attach":
        fields = {
            "ok": True, "measurement_evidence_id": _uuid_text(result.measurement_evidence_id),
            "measurement_record_id": _uuid_text(result.measurement_record_id),
            "evidence_id": _uuid_text(result.evidence_id),
        }
    elif operation == "ledger.adjust":
        fields = {
            "ok": True, "correction_id": _uuid_text(result.correction_id),
            "source_entry_id": _uuid_text(result.source_entry_id),
            "reversal_entry_id": _uuid_text(result.reversal_entry_id),
            "replacement_entry_id": _uuid_text(result.replacement_entry_id)
                if result.replacement_entry_id is not None else None,
        }
    elif operation in {
        "agreement.create", "agreement.party.add", "agreement.party.remove",
        "agreement.version.create_draft",
    }:
        fields = {
            "ok": True, "action_code": result.action_code,
            "object_type": result.object_type, "object_id": _uuid_text(result.object_id),
            "agreement_id": _uuid_text(result.agreement_id),
        }
    elif operation.startswith("labor_compensation.") and operation != "labor_compensation.summary":
        fields = {
            "ok": True, "action_code": result["action_code"],
            "object_type": result["object_type"], "object_id": _uuid_text(result["object_id"]),
        }
    elif operation == "project.decision.create":
        fields = {"ok": True, "decision_id": _uuid_text(result)}
    else:
        raise CommandError("INTERNAL_ERROR", "command output mapping is not registered")
    return _output(model, fields)


def _query_output(operation: str, result):
    if not isinstance(result, ReadModel):
        raise CommandError("INTERNAL_ERROR", "QueryEndpoint returned an unapproved result type")
    data = _read_value(dict(result.data))
    model = OPERATION_DTO_CONTRACTS[operation][1]
    if operation in {"contribution_input.list_own", "contribution_input.list_project"}:
        items = []
        for item in data.get("items", []):
            normalized = _pick(ContributionInputReadDTO, item)
            normalized["values"] = [
                _pick(InputValueReadDTO, child) for child in item.get("values", [])
            ]
            normalized["evidence"] = [
                _pick(EvidenceReadDTO, child) for child in item.get("evidence", [])
            ]
            items.append(normalized)
        fields = {"ok": True, "items": items}
    elif operation == "contribution_input.review_process":
        fields = _pick(OPERATION_DTO_CONTRACTS[operation][1], data)
        fields["measurement_history"] = [
            _pick(ReviewProcessHistoryItem, item)
            for item in data.get("measurement_history", [])
        ]
        fields["review_history"] = [
            _pick(ReviewProcessHistoryItem, item)
            for item in data.get("review_history", [])
        ]
    elif operation in {"evidence.list_for_input", "evidence.list_for_measurement"}:
        fields = {
            "ok": True,
            "items": [_pick(EvidenceReadDTO, item) for item in data.get("items", [])],
        }
    elif operation == "review.list_project":
        fields = {
            "ok": True,
            "verification_records": [
                _pick(ReviewRecordReadDTO, item)
                for item in data.get("verification_records", [])
            ],
            "acceptances": [
                _pick(ReviewRecordReadDTO, item)
                for item in data.get("acceptances", [])
            ],
        }
    elif operation == "measurement.list_project":
        fields = {
            "ok": True,
            "items": [_pick(MeasurementReadDTO, item) for item in data.get("items", [])],
        }
    elif operation == "contribution.list_project":
        items = []
        for item in data.get("items", []):
            normalized = _pick(ContributionReadDTO, item)
            normalized["sources"] = [
                _pick(ContributionSourceReadDTO, child) for child in item.get("sources", [])
            ]
            normalized["valuations"] = [
                _pick(ValuationReadDTO, child) for child in item.get("valuations", [])
            ]
            items.append(normalized)
        fields = {"ok": True, "items": items}
    elif operation in {"ledger.list_own", "ledger.list_project"}:
        fields = {
            "ok": True,
            "entries": [_pick(LedgerEntryReadDTO, item) for item in data.get("entries", [])],
        }
    elif operation in {"ledger.balance_own", "ledger.balance_project"}:
        fields = {
            "ok": True,
            "balances": [_pick(BalanceReadDTO, item) for item in data.get("balances", [])],
        }
    elif operation == "labor_compensation.summary":
        from tools.mcp_server.operation_dto_contracts import LaborCompensationSummaryItem
        fields = {"ok": True, "items": [
            _pick(LaborCompensationSummaryItem, item) for item in data.get("items", [])
        ]}
    elif operation == "project.decision.list":
        items = []
        for item in data.get("items", []):
            normalized = _pick(ProjectDecisionReadDTO, item)
            normalized["participants"] = [
                _pick(DecisionParticipantReadDTO, child)
                for child in item.get("participants", [])
            ]
            items.append(normalized)
        fields = {"ok": True, "items": items}
    else:
        raise CommandError("INTERNAL_ERROR", "query output mapping is not registered")
    return _output(model, fields)


def _public_error(error: Exception) -> ToolError:
    if isinstance(error, ValidationError):
        return ToolError("INVALID_REQUEST: Request is invalid")
    if isinstance(error, CommandError):
        descriptions = {
            "FORBIDDEN": "Request is not authorized",
            "INVALID_REQUEST": "Request is invalid",
            "STATE_CONFLICT": "Request conflicts with the current state",
            "DOMAIN_INVARIANT": "Request violates a business rule",
            "NOT_FOUND": "Requested object was not found",
            "INTERNAL_ERROR": "Application operation failed",
        }
        return ToolError(f"{error.code}: {descriptions.get(error.code, 'Application operation failed')}")
    logger.exception("Unexpected CI catalog MCP operation failure", exc_info=error)
    return ToolError("INTERNAL_ERROR: Application operation failed")



def _register_closed_tool(server: MCPServer, *, handler, name: str, description: str) -> None:
    """Register a fixed tool and close the SDK-generated top-level argument model.

    MCP SDK 2.4.0 builds function argument models on ArgModelBase, whose default
    extra policy is ignore. This CI adapter changes that generated model to
    extra=forbid and refreshes the published schema so top-level spoof fields
    are rejected as well as nested DTO extras.
    """
    server.add_tool(handler, name=name, description=description, structured_output=True)
    manager = getattr(server, "_tool_manager", None)
    tool = manager.get_tool(name) if manager is not None else None
    if tool is None:
        raise CommandError("INTERNAL_ERROR", "MCP SDK did not register the fixed tool")
    argument_model = tool.fn_metadata.arg_model
    config = dict(argument_model.model_config)
    config["extra"] = "forbid"
    argument_model.model_config = ConfigDict(**config)
    argument_model.model_rebuild(force=True)
    schema = argument_model.model_json_schema(by_alias=True)
    schema.pop("title", None)
    if schema.get("additionalProperties") is not False:
        raise CommandError("INTERNAL_ERROR", "MCP SDK argument schema is not closed")
    tool.parameters = schema



def register_pilot_contribution_input_tool(server: MCPServer, *, application) -> None:
    """Register only self-service ContributionInput creation on a composed pilot server.

    The application must be the guarded pilot input application. The public DTO
    contains no actor, participant, role or permission fields; Core derives the
    subject participant from the authenticated ActorContext.
    """
    from tools.command_layer.contribution_input_application import CREATE_OWN

    if not callable(getattr(getattr(application, "command_endpoint", None), "handle", None)):
        raise CommandError("INVALID_REQUEST", "pilot ContributionInput CommandEndpoint is required")
    registry = getattr(application, "command_registry", None)
    if not getattr(registry, "frozen", False) or CREATE_OWN not in registry.definitions:
        raise CommandError("INVALID_REQUEST", "pilot ContributionInput create-own command is not registered")

    input_model, output_model = OPERATION_DTO_CONTRACTS[CREATE_OWN]

    def contribution_input_create_own(project_id, payload, ctx):
        try:
            actor = _actor(ctx)
            parsed = input_model.model_validate(payload)
            request = CommandRequest(
                command_name=CREATE_OWN,
                project_id=_uuid_bytes(project_id),
                payload=_core_value(parsed.model_dump(mode="python")),
            )
            result = application.command_endpoint.handle(request, actor)
            return _command_output(CREATE_OWN, result)
        except Exception as error:
            raise _public_error(error) from error

    contribution_input_create_own.__name__ = "tool_contribution_input_create_own"
    contribution_input_create_own.__annotations__ = {
        "project_id": UUID7, "payload": input_model, "ctx": Context,
        "return": output_model,
    }
    _register_closed_tool(
        server,
        name="clm.contribution_input.create_own",
        description="Register a ContributionInput for the authenticated participant only; participant identity is derived by Core.",
        handler=contribution_input_create_own,
    )


def create_ci_catalog_business_server(*, application=None, applications: Mapping[str, object] | None = None) -> MCPServer:
    """Register the fixed 23-tool catalogue against one unified or legacy CI surface."""
    if (application is None) == (applications is None):
        raise CommandError("INVALID_REQUEST", "provide exactly one unified application or component mapping")
    if application is not None:
        if not callable(getattr(getattr(application, "command_endpoint", None), "handle", None)) or not callable(getattr(getattr(application, "query_endpoint", None), "handle", None)):
            raise CommandError("INVALID_REQUEST", "unified Core Command and Query endpoints are required")
        if not getattr(getattr(application, "command_registry", None), "frozen", False):
            raise CommandError("INVALID_REQUEST", "unified Core command registry must be frozen")
        if not isinstance(getattr(application, "command_registry", None).definitions, Mapping):
            raise CommandError("INVALID_REQUEST", "unified Core command registry is invalid")
        selected_applications = None
    else:
        if not isinstance(applications, Mapping) or set(applications) != SURFACES:
            raise CommandError("INVALID_REQUEST", "all four named CI application surfaces are required")
        selected_applications = applications

    for operation, surface in OPERATION_SURFACES.items():
        app = application if application is not None else selected_applications[surface]
        if not callable(getattr(app.command_endpoint, "handle", None)):
            raise CommandError("INVALID_REQUEST", f"{surface} has no CommandEndpoint")
        if not callable(getattr(app.query_endpoint, "handle", None)):
            raise CommandError("INVALID_REQUEST", f"{surface} has no QueryEndpoint")
        if OPERATION_ENDPOINTS[operation] == "CommandEndpoint":
            if operation not in app.command_registry.definitions:
                raise CommandError("INVALID_REQUEST", f"{surface} does not register {operation}")
        else:
            try:
                app.query_registry.get(operation)
            except Exception:
                raise CommandError("INVALID_REQUEST", f"{surface} does not register {operation}") from None

    server = MCPServer("CLM CI Catalog Business Tools")

    def make_command_handler(operation, application, input_model, output_model):
        def handler(project_id, payload, ctx):
            try:
                actor = _actor(ctx)
                parsed = input_model.model_validate(payload)
                core_payload = _core_value(parsed.model_dump(mode="python"))
                request = CommandRequest(
                    command_name=operation,
                    project_id=_uuid_bytes(project_id),
                    payload=core_payload,
                )
                result = application.command_endpoint.handle(request, actor)
                return _command_output(operation, result)
            except Exception as error:
                raise _public_error(error) from error

        handler.__name__ = "tool_" + operation.replace(".", "_")
        handler.__annotations__ = {
            "project_id": UUID7, "payload": input_model, "ctx": Context,
            "return": output_model,
        }
        return handler

    def make_query_handler(operation, application, input_model, output_model):
        def handler(project_id, filters, ctx):
            try:
                actor = _actor(ctx)
                parsed = input_model.model_validate(filters)
                request = QueryRequest(
                    query_name=operation,
                    project_id=_uuid_bytes(project_id),
                    filters=_core_value(parsed.model_dump(mode="python")),
                )
                result = application.query_endpoint.handle(request, actor)
                return _query_output(operation, result)
            except Exception as error:
                raise _public_error(error) from error

        handler.__name__ = "tool_" + operation.replace(".", "_")
        handler.__annotations__ = {
            "project_id": UUID7, "filters": input_model, "ctx": Context,
            "return": output_model,
        }
        return handler

    for operation, (input_model, output_model) in OPERATION_DTO_CONTRACTS.items():
        if input_model is None:
            continue
        operation_application = application if application is not None else selected_applications[OPERATION_SURFACES[operation]]
        tool_name = "clm." + operation
        if OPERATION_ENDPOINTS[operation] == "CommandEndpoint":
            _register_closed_tool(
                server,
                name=tool_name,
                description=f"CI-only fixed command candidate for {operation}; Core authorization remains authoritative.",
                handler=make_command_handler(operation, operation_application, input_model, output_model),
            )
        else:
            _register_closed_tool(
                server,
                name=tool_name,
                description=f"CI-only fixed query candidate for {operation}; QueryEndpoint authorization remains authoritative.",
                handler=make_query_handler(operation, operation_application, input_model, output_model),
            )

    return server


def create_ci_authenticated_catalog_business_app(
    *,
    token_verifier,
    identity_resolver,
    application=None,
    applications: Mapping[str, object] | None = None,
    required_scope: str = "clm:mcp",
):
    """Compose the CI-only catalog with one unified Core surface or legacy slices."""
    server = create_ci_catalog_business_server(application=application, applications=applications)
    return create_authenticated_streamable_http_app(
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        server=server,
        required_scope=required_scope,
    )
