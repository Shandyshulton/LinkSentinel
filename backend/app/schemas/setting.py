from pydantic import BaseModel, ConfigDict


class SettingResponse(BaseModel):
    """Preferensi yang dikembalikan ke klien.

    Nilai default dipakai untuk lazy creation: perangkat yang belum pernah
    menyimpan preferensi langsung menerima nilai ini tanpa INSERT.
    """

    model_config = ConfigDict(from_attributes=True)

    save_history: bool = True
    risk_warnings: bool = True
    reminder_notifications: bool = False
    strict_mode: bool = False


class SettingUpdate(BaseModel):
    save_history: bool | None = None
    risk_warnings: bool | None = None
    reminder_notifications: bool | None = None
    strict_mode: bool | None = None
