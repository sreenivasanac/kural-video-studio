"""Layer 1/2/3 Config CRUD routers: presets, keyterm packs, prompt templates, settings, device modules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_db_session, require_scope
from kural_api.schemas import (
    ChannelPresetCreate,
    ChannelPresetPatch,
    ChannelPresetResponse,
    DeviceModulePrefResponse,
    DeviceModulePrefUpdate,
    GlobalSettingsPatchRequest,
    GlobalSettingsResponse,
    KeytermPackCreate,
    KeytermPackPatch,
    KeytermPackResponse,
    PromptTemplateCreate,
    PromptTemplatePatch,
    PromptTemplateResponse,
)
from kural_core.models import (
    ChannelPreset,
    DeviceModulePref,
    GlobalSettings,
    KeytermPack,
    PromptTemplate,
    User,
)

router = APIRouter(prefix="/api", tags=["config"])


# ---------------------------------------------------------------------------
# Channel Presets (/api/presets)
# ---------------------------------------------------------------------------


def _preset_dto(row: ChannelPreset) -> ChannelPresetResponse:
    return ChannelPresetResponse(
        id=row.id,
        name=row.name,
        match_rules_json=row.match_rules_json or {},
        asr_provider_chain_json=list(row.asr_provider_chain_json or []),
        keyterm_pack_id=row.keyterm_pack_id,
        prompt_template_id=row.prompt_template_id,
        pacing_preset_json=row.pacing_preset_json or {},
        auto_car_export=row.auto_car_export,
        priority=row.priority,
        is_builtin=row.is_builtin,
        updated_at=row.updated_at,
    )


@router.get("/presets", response_model=list[ChannelPresetResponse])
async def list_presets(
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[ChannelPresetResponse]:
    rows = list((await session.scalars(select(ChannelPreset).order_by(ChannelPreset.priority.asc()))).all())
    return [_preset_dto(r) for r in rows]


@router.post("/presets", response_model=ChannelPresetResponse, status_code=status.HTTP_201_CREATED)
async def create_preset(
    payload: ChannelPresetCreate,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ChannelPresetResponse:
    existing = await session.scalar(select(ChannelPreset).where(ChannelPreset.name == payload.name))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Preset '{payload.name}' already exists.")
    row = ChannelPreset(
        name=payload.name,
        match_rules_json=payload.match_rules_json,
        asr_provider_chain_json=payload.asr_provider_chain_json,
        keyterm_pack_id=payload.keyterm_pack_id,
        prompt_template_id=payload.prompt_template_id,
        pacing_preset_json=payload.pacing_preset_json,
        auto_car_export=payload.auto_car_export,
        priority=payload.priority,
        is_builtin=False,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _preset_dto(row)


@router.get("/presets/{preset_id}", response_model=ChannelPresetResponse)
async def get_preset(
    preset_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> ChannelPresetResponse:
    row = await session.get(ChannelPreset, preset_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Channel preset not found.")
    return _preset_dto(row)


@router.patch("/presets/{preset_id}", response_model=ChannelPresetResponse)
async def update_preset(
    preset_id: str,
    payload: ChannelPresetPatch,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ChannelPresetResponse:
    row = await session.get(ChannelPreset, preset_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Channel preset not found.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, val)
    await session.commit()
    await session.refresh(row)
    return _preset_dto(row)


@router.delete("/presets/{preset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_preset(
    preset_id: str,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    row = await session.get(ChannelPreset, preset_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Channel preset not found.")
    await session.delete(row)
    await session.commit()


# ---------------------------------------------------------------------------
# Keyterm Packs (/api/keyterm-packs)
# ---------------------------------------------------------------------------


def _pack_dto(row: KeytermPack) -> KeytermPackResponse:
    return KeytermPackResponse(
        id=row.id,
        name=row.name,
        language_tags_json=list(row.language_tags_json or []),
        terms_json=list(row.terms_json or []),
        description=row.description,
        updated_at=row.updated_at,
    )


@router.get("/keyterm-packs", response_model=list[KeytermPackResponse])
async def list_keyterm_packs(
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[KeytermPackResponse]:
    rows = list((await session.scalars(select(KeytermPack).order_by(KeytermPack.name.asc()))).all())
    return [_pack_dto(r) for r in rows]


@router.post("/keyterm-packs", response_model=KeytermPackResponse, status_code=status.HTTP_201_CREATED)
async def create_keyterm_pack(
    payload: KeytermPackCreate,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> KeytermPackResponse:
    existing = await session.scalar(select(KeytermPack).where(KeytermPack.name == payload.name))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Keyterm pack '{payload.name}' already exists.")
    row = KeytermPack(
        name=payload.name,
        language_tags_json=payload.language_tags_json,
        terms_json=payload.terms_json,
        description=payload.description,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _pack_dto(row)


@router.get("/keyterm-packs/{pack_id}", response_model=KeytermPackResponse)
async def get_keyterm_pack(
    pack_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> KeytermPackResponse:
    row = await session.get(KeytermPack, pack_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Keyterm pack not found.")
    return _pack_dto(row)


@router.patch("/keyterm-packs/{pack_id}", response_model=KeytermPackResponse)
async def update_keyterm_pack(
    pack_id: str,
    payload: KeytermPackPatch,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> KeytermPackResponse:
    row = await session.get(KeytermPack, pack_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Keyterm pack not found.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, val)
    await session.commit()
    await session.refresh(row)
    return _pack_dto(row)


@router.delete("/keyterm-packs/{pack_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_keyterm_pack(
    pack_id: str,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    row = await session.get(KeytermPack, pack_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Keyterm pack not found.")
    await session.delete(row)
    await session.commit()


# ---------------------------------------------------------------------------
# Prompt Templates (/api/prompt-templates)
# ---------------------------------------------------------------------------


def _tpl_dto(row: PromptTemplate) -> PromptTemplateResponse:
    return PromptTemplateResponse(
        id=row.id,
        name=row.name,
        kind=row.kind,
        system_prompt=row.system_prompt,
        user_prompt_template=row.user_prompt_template,
        output_schema_json=row.output_schema_json,
        preferred_llm_json=row.preferred_llm_json,
        is_default=row.is_default,
        updated_at=row.updated_at,
    )


@router.get("/prompt-templates", response_model=list[PromptTemplateResponse])
async def list_prompt_templates(
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[PromptTemplateResponse]:
    rows = list((await session.scalars(select(PromptTemplate).order_by(PromptTemplate.name.asc()))).all())
    return [_tpl_dto(r) for r in rows]


@router.post(
    "/prompt-templates", response_model=PromptTemplateResponse, status_code=status.HTTP_201_CREATED
)
async def create_prompt_template(
    payload: PromptTemplateCreate,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> PromptTemplateResponse:
    existing = await session.scalar(select(PromptTemplate).where(PromptTemplate.name == payload.name))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Prompt template '{payload.name}' already exists.")
    row = PromptTemplate(
        name=payload.name,
        kind=payload.kind,
        system_prompt=payload.system_prompt,
        user_prompt_template=payload.user_prompt_template,
        output_schema_json=payload.output_schema_json,
        preferred_llm_json=payload.preferred_llm_json,
        is_default=payload.is_default,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _tpl_dto(row)


@router.get("/prompt-templates/{template_id}", response_model=PromptTemplateResponse)
async def get_prompt_template(
    template_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> PromptTemplateResponse:
    row = await session.get(PromptTemplate, template_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Prompt template not found.")
    return _tpl_dto(row)


@router.patch("/prompt-templates/{template_id}", response_model=PromptTemplateResponse)
async def update_prompt_template(
    template_id: str,
    payload: PromptTemplatePatch,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> PromptTemplateResponse:
    row = await session.get(PromptTemplate, template_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Prompt template not found.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, val)
    await session.commit()
    await session.refresh(row)
    return _tpl_dto(row)


@router.delete("/prompt-templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt_template(
    template_id: str,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    row = await session.get(PromptTemplate, template_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Prompt template not found.")
    await session.delete(row)
    await session.commit()


# ---------------------------------------------------------------------------
# Global Settings (/api/settings) & Device Modules (/api/devices/{profile}/modules)
# ---------------------------------------------------------------------------


@router.get("/settings", response_model=GlobalSettingsResponse)
async def get_global_settings(
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> GlobalSettingsResponse:
    row = await session.get(GlobalSettings, "default")
    if row is None:
        row = GlobalSettings(id="default", settings_json={})
        session.add(row)
        await session.commit()
        await session.refresh(row)
    return GlobalSettingsResponse(id=row.id, settings=row.settings_json or {}, updated_at=row.updated_at)


@router.patch("/settings", response_model=GlobalSettingsResponse)
async def patch_global_settings(
    payload: GlobalSettingsPatchRequest,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> GlobalSettingsResponse:
    row = await session.get(GlobalSettings, "default")
    if row is None:
        row = GlobalSettings(id="default", settings_json=payload.settings)
        session.add(row)
    else:
        merged = dict(row.settings_json or {})
        merged.update(payload.settings)
        row.settings_json = merged
    await session.commit()
    await session.refresh(row)
    return GlobalSettingsResponse(id=row.id, settings=row.settings_json or {}, updated_at=row.updated_at)


@router.get("/devices/modules", response_model=list[DeviceModulePrefResponse])
async def list_device_modules(
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[DeviceModulePrefResponse]:
    rows = list(
        (
            await session.scalars(
                select(DeviceModulePref).order_by(DeviceModulePref.device_profile.asc())
            )
        ).all()
    )
    return [
        DeviceModulePrefResponse(
            id=row.id,
            device_profile=row.device_profile,  # type: ignore[arg-type]
            enabled_modules=dict(row.enabled_modules_json or {}),
            default_tab=row.default_tab,
            compact_density=row.compact_density,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.get("/devices/{profile}/modules", response_model=DeviceModulePrefResponse)
async def get_device_modules(
    profile: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> DeviceModulePrefResponse:
    if profile not in {"extension_desktop", "web_desktop", "pwa_mobile"}:
        raise HTTPException(status_code=422, detail=f"Invalid device profile '{profile}'.")
    row = await session.scalar(
        select(DeviceModulePref).where(DeviceModulePref.device_profile == profile)
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Device profile '{profile}' not found.")
    return DeviceModulePrefResponse(
        id=row.id,
        device_profile=row.device_profile,  # type: ignore[arg-type]
        enabled_modules=dict(row.enabled_modules_json or {}),
        default_tab=row.default_tab,
        compact_density=row.compact_density,
        updated_at=row.updated_at,
    )


@router.put("/devices/{profile}/modules", response_model=DeviceModulePrefResponse)
async def update_device_modules(
    profile: str,
    payload: DeviceModulePrefUpdate,
    _user: User = Depends(require_scope("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> DeviceModulePrefResponse:
    if profile not in {"extension_desktop", "web_desktop", "pwa_mobile"}:
        raise HTTPException(status_code=422, detail=f"Invalid device profile '{profile}'.")
    row = await session.scalar(
        select(DeviceModulePref).where(DeviceModulePref.device_profile == profile)
    )
    if row is None:
        row = DeviceModulePref(
            device_profile=profile,
            enabled_modules_json=payload.enabled_modules,
            default_tab=payload.default_tab,
            compact_density=payload.compact_density,
        )
        session.add(row)
    else:
        row.enabled_modules_json = payload.enabled_modules
        row.default_tab = payload.default_tab
        row.compact_density = payload.compact_density
    await session.commit()
    await session.refresh(row)
    return DeviceModulePrefResponse(
        id=row.id,
        device_profile=row.device_profile,  # type: ignore[arg-type]
        enabled_modules=dict(row.enabled_modules_json or {}),
        default_tab=row.default_tab,
        compact_density=row.compact_density,
        updated_at=row.updated_at,
    )
