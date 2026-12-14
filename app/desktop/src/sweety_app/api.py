from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import Database
from .model_choices import PROVIDERS, list_models
from .about import AboutContentError
from .persona_safety import PersonaReviewUnavailable, PersonaSafetyError
from .repositories import ConflictError, NotFoundError, Repository, RepositoryError
from .schemas import CodexTestPayload, CustomItemPayload, SettingsPayload, TargetPayload
from .codex import CodexError, CodexService


class MonitorController(Protocol):
    def start(self) -> bool: ...
    def stop(self) -> bool: ...
    def snapshot(self) -> dict[str, Any]: ...


class UpdateSource(Protocol):
    def snapshot(self) -> dict[str, Any]: ...


class PersonaValidator(Protocol):
    def validate_persona(self, text: str, settings: dict[str, Any]) -> None: ...


class AboutLoader(Protocol):
    def load(self) -> str: ...


def _validate_new_target_name(name: str) -> None:
    if not name.strip() or len(name) > 200:
        raise RepositoryError("invalid_target_name")


def _target_for_api(target: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": target["id"],
        "name": target["name"],
        "ageGroup": target["age_group"],
        "gender": target["gender"],
        "personaId": target["persona_id"],
        "personaSource": target["persona_source"],
        "weaponId": target["weapon_id"],
        "weaponSource": target["weapon_source"],
        "replyEnabled": target["reply_enabled"],
        "status": target["status"],
        "roundTrips": target["round_trips"],
        "firstReplyAt": target["first_reply_at"],
        "lastReplyAt": target["last_reply_at"],
        "endedAt": target["ended_at"],
    }


def _custom_for_api(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item["id"],
        "name": item["name"],
        "text": item["text"],
        "imageDataUrl": item["image_data_url"],
        "sourceBaseId": item["source_base_id"],
        "createdAt": item["created_at"],
        "updatedAt": item["updated_at"],
    }


def _settings_for_api(settings: dict[str, Any]) -> dict[str, Any]:
    return {
        "aiProvider": settings["ai_provider"],
        "codexModel": settings["codex_model"],
        "historyLimit": settings.get("history_limit", 6),
        "userNames": settings.get("user_names", ""),
        "agnesApiKey": settings.get("agnes_api_key", ""),
        "agnesModel": settings.get("agnes_model", "agnes-3.0-flash"),
        "openAiApiKey": settings["openai_api_key"],
        "openAiModel": settings["openai_model"],
        "checkIntervalSeconds": settings["check_interval_seconds"],
        "replyDelayMinSeconds": settings["reply_delay_min_seconds"],
        "replyDelayMaxSeconds": settings["reply_delay_max_seconds"],
    }


def _metrics_for_api(metrics: dict[str, int]) -> dict[str, int]:
    return {
        "targetCount": metrics["target_count"],
        "totalRoundTrips": metrics["total_round_trips"],
        "totalDurationMs": metrics["total_duration_ms"],
        "endedCount": metrics["ended_count"],
    }


def create_app(
    database: Database,
    monitor: MonitorController | None = None,
    frontend_dist: str | Path | None = None,
    persona_validator: PersonaValidator | None = None,
    about_loader: AboutLoader | None = None,
    update_state: UpdateSource | None = None,
    line_service=None,
    codex_service=None,
    startup=None,
) -> FastAPI:
    database.migrate()
    repository = Repository(database)
    app = FastAPI(title="Sweety Local API", version="0.1.0")
    app.state.repository = repository
    app.state.monitor = monitor
    if startup is not None:
        @app.middleware('http')
        async def require_setup(request: Request, call_next):
            if startup.page != 'ready' and request.url.path != '/api/health':
                return JSONResponse(status_code=409, content={'code': 'setup_required',
                    'message': 'Please finish setup in Sweety.'})
            return await call_next(request)

    codex = codex_service if codex_service is not None else CodexService()

    @app.exception_handler(CodexError)
    async def handle_codex_error(_request: Request, exc: CodexError):
        return JSONResponse(status_code=503, content={'code': str(exc), 'message': str(exc)})

    @app.get('/api/ai/models')
    def model_choices(provider: str):
        if provider not in PROVIDERS:
            return JSONResponse(status_code=400, content={'code': 'invalid_model_source'})
        return JSONResponse(content=list_models(provider), headers={'Cache-Control': 'no-store'})

    @app.get('/api/codex/status')
    def codex_status(refresh: bool = False):
        return codex.status(refresh=refresh)

    @app.post('/api/codex/login')
    def codex_login():
        return codex.login()

    @app.post('/api/codex/test')
    def codex_test(payload: CodexTestPayload | None = None):
        model = payload.model if payload else repository.get_settings()['codex_model']
        return codex.test(model=model) if model else codex.test()

    def target_for_api(target):
        value = _target_for_api(target)
        value['lineBound'] = bool(target.get('line_mid'))
        value['lineAccount'] = target.get('line_account', '')
        value['lineMid'] = target.get('line_mid', '')
        value['lineKind'] = target.get('line_kind', 'person')
        value['lineAvailable'] = bool(line_service and line_service.connected()
            and target.get('line_account') == line_service.store.scope
            and any(c['id'] == target.get('line_mid') and not c['blocked'] for c in line_service.store.contacts()))
        return value

    def line_call(action, mutation=False):
        if line_service is None:
            raise RepositoryError('line_not_configured')
        if mutation and monitor is not None and monitor.snapshot().get('enabled'):
            raise RepositoryError('stop_monitor_first')
        try:
            with line_service.lock:
                return action()
        except ValueError as exc:
            raise RepositoryError(str(exc)) from exc

    @app.get('/api/line/status')
    def line_status():
        return line_service.snapshot() if line_service else {'status': 'disconnected'}

    @app.post('/api/line/login')
    def line_login():
        return line_call(lambda: line_service.login(), mutation=True)

    @app.post('/api/line/logout')
    def line_logout():
        line_call(lambda: line_service.disconnect(), mutation=True)
        return {'ok': True}

    @app.get('/api/line/contacts')
    def line_contacts():
        return line_call(lambda: line_service.store.contacts())

    @app.post('/api/line/contacts/refresh')
    def line_refresh():
        return line_call(lambda: line_service.refresh_contacts(), mutation=True)

    @app.post('/api/line/contacts/add', status_code=201)
    def line_add(payload: dict):
        parsed = TargetPayload.model_validate(payload.get('assignment', {}))
        if not isinstance(payload.get('contactId'), str):
            raise RepositoryError('line_contact_required')
        return line_call(lambda: target_for_api(line_service.store.add(payload['contactId'], parsed.model_dump())), mutation=True)

    @app.post('/api/line/targets/bind')
    def line_bind(payload: dict):
        if not all(isinstance(payload.get(key), str) for key in ('targetId','contactId')):
            raise RepositoryError('line_contact_required')
        return line_call(lambda: target_for_api(line_service.store.bind(payload['targetId'], payload['contactId'])), mutation=True)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:8890", "http://localhost:8890"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(RepositoryError)
    async def handle_repository_error(_request: Request, exc: RepositoryError) -> JSONResponse:
        status = 409 if isinstance(exc, ConflictError) else 404 if isinstance(exc, NotFoundError) else 400
        code = str(exc) or exc.code
        return JSONResponse(status_code=status, content={"code": code, "message": code})

    @app.exception_handler(PersonaSafetyError)
    async def handle_persona_safety_error(_request: Request, exc: PersonaSafetyError) -> JSONResponse:
        status = 503 if isinstance(exc, PersonaReviewUnavailable) else 422
        return JSONResponse(status_code=status, content={"code": exc.code, "message": exc.code})

    def validate_persona(text: str, settings: dict[str, Any]) -> None:
        if persona_validator is not None:
            persona_validator.validate_persona(text, settings)

    @app.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/update")
    def update() -> dict[str, Any]:
        return update_state.snapshot() if update_state is not None else {"checked": True, "updateAvailable": False}

    @app.get("/api/about")
    def about() -> Any:
        if about_loader is None:
            return JSONResponse(status_code=503, content={"code": "about_content_unavailable", "message": "about_content_unavailable"})
        try:
            return {"html": about_loader.load()}
        except AboutContentError:
            return JSONResponse(status_code=503, content={"code": "about_content_unavailable", "message": "about_content_unavailable"})

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        snapshot = monitor.snapshot() if monitor is not None else {"enabled": False}
        return {
            "version": 1,
            "monitoringEnabled": bool(snapshot.get("enabled")),
            "settings": _settings_for_api(repository.get_settings()),
            "basePersonas": repository.list_base_personas(),
            "line": line_service.snapshot() if line_service else {"status":"disconnected"},
            "targets": [target_for_api(item) for item in repository.list_targets()],
            "customPersonas": [_custom_for_api(item) for item in repository.list_custom_items("persona")],
            "customWeapons": [_custom_for_api(item) for item in repository.list_custom_items("weapon")],
        }

    @app.put("/api/state")
    def replace_state(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            settings = SettingsPayload.model_validate(payload.get("settings", {}))
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc
        settings_values = settings.model_dump()
        for field in ("user_names", "codex_model", "agnes_api_key", "agnes_model", "history_limit"):
            if field not in settings.model_fields_set:
                settings_values.pop(field, None)
        incoming_personas = payload.get("customPersonas", [])
        incoming_weapons = payload.get("customWeapons", [])
        existing_personas = {item["id"]: item for item in repository.list_custom_items("persona")}
        for item in incoming_personas:
            parsed = CustomItemPayload.model_validate(item)
            item_id = str(item["id"])
            existing = existing_personas.get(item_id)
            if existing is None or existing["text"] != parsed.text:
                validate_persona(parsed.text, settings_values)

        with repository.database.connect():
            repository.update_settings(settings_values)
            for kind, items in (("persona", incoming_personas), ("weapon", incoming_weapons)):
                for item in items:
                    parsed = CustomItemPayload.model_validate(item)
                    repository.save_custom_item(kind, parsed.model_dump(), str(item["id"]))

            existing_targets = {item["id"]: item for item in repository.list_targets()}
            incoming_target_ids: set[str] = set()
            for item in payload.get("targets", []):
                parsed = TargetPayload.model_validate(item)
                target_id = str(item["id"])
                incoming_target_ids.add(target_id)
                if target_id in existing_targets:
                    repository.update_target(target_id, {**parsed.model_dump(), "name": existing_targets[target_id]["name"]})
                else:
                    _validate_new_target_name(parsed.name)
                    repository.create_target({**parsed.model_dump(), "id": target_id})
                if item.get("status") == "ended":
                    repository.end_target(target_id)
                elif target_id in existing_targets and existing_targets[target_id]["status"] == "ended":
                    repository.revive_target(target_id)

            for target_id in set(existing_targets) - incoming_target_ids:
                repository.delete_target(target_id)

            for kind, items in (("persona", incoming_personas), ("weapon", incoming_weapons)):
                incoming_ids = {str(item["id"]) for item in items}
                for existing in repository.list_custom_items(kind):
                    if existing["id"] not in incoming_ids:
                        repository.delete_custom_item(kind, existing["id"])

        return state()

    @app.get("/api/dashboard")
    def dashboard() -> dict[str, int]:
        return _metrics_for_api(repository.dashboard_metrics())

    @app.put("/api/settings")
    def update_settings(payload: SettingsPayload) -> dict[str, Any]:
        values = payload.model_dump()
        for field in ("user_names", "codex_model", "agnes_api_key", "agnes_model", "history_limit"):
            if field not in payload.model_fields_set:
                values.pop(field, None)
        return _settings_for_api(repository.update_settings(values))

    @app.post("/api/targets", status_code=201)
    def create_target(payload: TargetPayload) -> dict[str, Any]:
        _validate_new_target_name(payload.name)
        return target_for_api(repository.create_target(payload.model_dump()))

    @app.put("/api/targets/{target_id}")
    def update_target(target_id: str, payload: TargetPayload) -> dict[str, Any]:
        current = repository.get_target(target_id)
        values = payload.model_dump()
        if current.get('line_mid'):
            values['name'] = current['name']
        return target_for_api(repository.update_target(target_id, values))

    @app.patch("/api/targets/{target_id}/reply")
    def update_reply(target_id: str, payload: dict[str, bool]) -> dict[str, Any]:
        return target_for_api(repository.update_target(target_id, {"reply_enabled": bool(payload.get("replyEnabled"))}))

    @app.post("/api/targets/{target_id}/end")
    def end_target(target_id: str) -> dict[str, Any]:
        return target_for_api(repository.end_target(target_id))

    @app.post("/api/targets/{target_id}/revive")
    def revive_target(target_id: str) -> dict[str, Any]:
        return target_for_api(repository.revive_target(target_id))

    @app.delete("/api/targets/{target_id}", status_code=204)
    def delete_target(target_id: str) -> None:
        repository.delete_target(target_id)

    @app.post("/api/catalog/custom/{kind}", status_code=201)
    def create_custom(kind: str, payload: CustomItemPayload) -> dict[str, Any]:
        if kind not in {"persona", "weapon"}:
            raise NotFoundError("catalog_kind_not_found")
        if kind == "persona":
            validate_persona(payload.text, repository.get_settings())
        return _custom_for_api(repository.save_custom_item(kind, payload.model_dump()))

    @app.put("/api/catalog/custom/{kind}/{item_id}")
    def update_custom(kind: str, item_id: str, payload: CustomItemPayload) -> dict[str, Any]:
        if kind not in {"persona", "weapon"}:
            raise NotFoundError("catalog_kind_not_found")
        if kind == "persona":
            validate_persona(payload.text, repository.get_settings())
        return _custom_for_api(repository.save_custom_item(kind, payload.model_dump(), item_id))

    @app.delete("/api/catalog/custom/{kind}/{item_id}", status_code=204)
    def delete_custom(kind: str, item_id: str) -> None:
        if kind not in {"persona", "weapon"}:
            raise NotFoundError("catalog_kind_not_found")
        repository.delete_custom_item(kind, item_id)

    @app.get("/api/monitor/status")
    def monitor_status() -> dict[str, Any]:
        return monitor.snapshot() if monitor is not None else {"enabled": False, "testMode": False, "status": "not_configured"}

    @app.post("/api/monitor/start")
    def monitor_start() -> Any:
        if monitor is None:
            return JSONResponse(status_code=503, content={"code": "monitor_not_configured", "message": "monitor_not_configured"})
        monitor.start()
        return monitor.snapshot()

    @app.post("/api/monitor/stop")
    def monitor_stop() -> Any:
        if monitor is None:
            return JSONResponse(status_code=503, content={"code": "monitor_not_configured", "message": "monitor_not_configured"})
        monitor.stop()
        return monitor.snapshot()

    if frontend_dist is not None and Path(frontend_dist).is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    return app
