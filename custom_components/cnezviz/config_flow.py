"""Config flow for EZVIZ."""

from collections.abc import Mapping
import logging
from typing import TYPE_CHECKING, Any

from .pyezvizapi_cn.client import EzvizClient
from .pyezvizapi_cn.exceptions import (
    AuthTestResultFailed,
    EzvizAuthVerificationCode,
    InvalidHost,
    InvalidURL,
    PyEzvizError,
)
from .pyezvizapi_cn.test_cam_rtsp import TestRTSPAuth
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_IP_ADDRESS,
    CONF_PASSWORD,
    CONF_TIMEOUT,
    CONF_TYPE,
    CONF_URL,
    CONF_USERNAME,
)
from homeassistant.core import callback

from .const import (
    ATTR_SERIAL,
    ATTR_TYPE_CAMERA,
    ATTR_TYPE_CLOUD,
    CHINA_URL,
    CONF_FFMPEG_ARGUMENTS,
    CONF_RFSESSION_ID,
    CONF_RTSP_PASSWORD,
    CONF_RTSP_USERNAME,
    CONF_SESSION_ID,
    DEFAULT_CAMERA_USERNAME,
    DEFAULT_FFMPEG_ARGUMENTS,
    DEFAULT_TIMEOUT,
    DOMAIN,
)
from .coordinator import EzvizConfigEntry

_LOGGER = logging.getLogger(__name__)
DEFAULT_OPTIONS = {
    CONF_FFMPEG_ARGUMENTS: DEFAULT_FFMPEG_ARGUMENTS,
    CONF_TIMEOUT: DEFAULT_TIMEOUT,
}
# RTSP defaults live on the cloud account entry, so cameras can be created
# automatically instead of asking for credentials a second time.
CLOUD_DEFAULT_OPTIONS = {
    **DEFAULT_OPTIONS,
    CONF_RTSP_USERNAME: DEFAULT_CAMERA_USERNAME,
    CONF_RTSP_PASSWORD: "",
}
CONF_SMS_CODE = "sms_code"
CONF_MANUAL_CAMERA = "__manual_camera__"


def _validate_and_create_auth(data: dict) -> dict[str, Any]:
    """Try to login to EZVIZ cloud account and return token."""
    # Verify cloud credentials by attempting a login request with username and password.
    # Return login token.

    ezviz_client = EzvizClient(
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        data[CONF_URL],
        data.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
    )

    ezviz_token = ezviz_client.login(data.get(CONF_SMS_CODE))

    return {
        CONF_SESSION_ID: ezviz_token[CONF_SESSION_ID],
        CONF_RFSESSION_ID: ezviz_token[CONF_RFSESSION_ID],
        CONF_URL: ezviz_token["api_url"],
        CONF_USERNAME: data[CONF_USERNAME],
        CONF_PASSWORD: data[CONF_PASSWORD],
        CONF_TYPE: ATTR_TYPE_CLOUD,
    }


def _test_camera_rtsp_creds(data: dict) -> None:
    """Try DESCRIBE on RTSP camera with credentials."""

    test_rtsp = TestRTSPAuth(
        data[CONF_IP_ADDRESS],
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        data.get(CONF_FFMPEG_ARGUMENTS, DEFAULT_FFMPEG_ARGUMENTS),
    )

    test_rtsp.main()


class EzvizConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for EZVIZ."""

    VERSION = 1

    ip_address: str
    username: str | None
    password: str | None
    camera_serial: str | None = None
    auth_input: dict[str, Any] | None = None
    reauth_entry: EzvizConfigEntry | None = None
    unique_id: str

    @callback
    def _cloud_auth_schema(self) -> vol.Schema:
        """Build the cloud login form, including the camera RTSP defaults."""
        prefill: dict[str, Any] = self.auth_input or {}
        return vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME,
                    default=prefill.get(CONF_USERNAME, vol.UNDEFINED),
                ): str,
                vol.Required(CONF_PASSWORD): str,
                vol.Optional(
                    CONF_RTSP_USERNAME,
                    default=prefill.get(
                        CONF_RTSP_USERNAME, DEFAULT_CAMERA_USERNAME
                    ),
                ): str,
                vol.Optional(
                    CONF_RTSP_PASSWORD, default=""
                ): str,
                vol.Optional(
                    CONF_FFMPEG_ARGUMENTS,
                    default=prefill.get(
                        CONF_FFMPEG_ARGUMENTS, DEFAULT_FFMPEG_ARGUMENTS
                    ),
                ): str,
            }
        )

    async def _async_validate_cloud_auth(
        self,
        user_input: dict[str, Any],
    ) -> ConfigFlowResult:
        """Validate cloud auth input and create or update a config entry."""
        try:
            auth_data = await self.hass.async_add_executor_job(
                _validate_and_create_auth, user_input
            )

        except InvalidURL:
            return self.async_show_cloud_auth_form("invalid_host")

        except InvalidHost:
            return self.async_show_cloud_auth_form("cannot_connect")

        except EzvizAuthVerificationCode:
            self.auth_input = dict(user_input)
            return await self.async_step_mfa()

        except PyEzvizError:
            if CONF_SMS_CODE in user_input:
                return self.async_show_mfa_form("invalid_auth")
            return self.async_show_cloud_auth_form("invalid_auth")

        except Exception:
            _LOGGER.exception("Unexpected exception")
            return self.async_abort(reason="unknown")

        if self.reauth_entry is not None:
            return self.async_update_reload_and_abort(
                self.reauth_entry,
                data=auth_data,
            )

        return self.async_create_entry(
            title=user_input[CONF_USERNAME],
            data=auth_data,
            options=self._build_cloud_options(user_input),
        )

    def _build_cloud_options(self, user_input: dict[str, Any]) -> dict[str, Any]:
        """Build cloud entry options, keeping the RTSP defaults entered on step 1."""
        return {
            **CLOUD_DEFAULT_OPTIONS,
            CONF_RTSP_USERNAME: (
                user_input.get(CONF_RTSP_USERNAME) or DEFAULT_CAMERA_USERNAME
            ),
            CONF_RTSP_PASSWORD: user_input.get(CONF_RTSP_PASSWORD) or "",
            CONF_FFMPEG_ARGUMENTS: (
                user_input.get(CONF_FFMPEG_ARGUMENTS) or DEFAULT_FFMPEG_ARGUMENTS
            ),
        }

    @callback
    def async_show_cloud_auth_form(
        self,
        error: str,
    ) -> ConfigFlowResult:
        """Redisplay the current cloud auth form with an error."""
        errors = {"base": error}
        if self.reauth_entry is not None:
            data_schema = vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME, default=self.reauth_entry.title
                    ): vol.In([self.reauth_entry.title]),
                    vol.Required(CONF_PASSWORD): str,
                }
            )
            return self.async_show_form(
                step_id="reauth_confirm",
                data_schema=data_schema,
                errors=errors,
            )

        return self.async_show_form(
            step_id="user",
            data_schema=self._cloud_auth_schema(),
            errors=errors,
        )

    @callback
    def async_show_mfa_form(self, error: str | None = None) -> ConfigFlowResult:
        """Show the MFA verification code form."""
        return self.async_show_form(
            step_id="mfa",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SMS_CODE): str,
                }
            ),
            errors={"base": error} if error else {},
        )

    async def _validate_and_create_camera_rtsp(self, data: dict) -> ConfigFlowResult:
        """Try DESCRIBE on RTSP camera with credentials."""

        cloud_account_present = False

        for item in self._async_current_entries():
            if item.data.get(CONF_TYPE) == ATTR_TYPE_CLOUD:
                cloud_account_present = item.data.get(CONF_SESSION_ID) is not None
                break

        # Abort flow if user removed cloud account before adding camera.
        if not cloud_account_present:
            return self.async_abort(reason="ezviz_cloud_account_missing")

        await self.hass.async_add_executor_job(_test_camera_rtsp_creds, data)

        return self.async_create_entry(
            title=data[ATTR_SERIAL],
            data={
                CONF_USERNAME: data[CONF_USERNAME],
                CONF_PASSWORD: data[CONF_PASSWORD],
                CONF_TYPE: ATTR_TYPE_CAMERA,
            },
            options={
                **DEFAULT_OPTIONS,
                CONF_FFMPEG_ARGUMENTS: data.get(
                    CONF_FFMPEG_ARGUMENTS, DEFAULT_FFMPEG_ARGUMENTS
                ),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: EzvizConfigEntry,
    ) -> EzvizOptionsFlowHandler:
        """Get the options flow for this handler."""
        return EzvizOptionsFlowHandler()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow initiated by the user."""

        # 云账号已存在时，再次「添加条目」进入摄像头添加流程（支持多摄像头）
        if self._cloud_entries():
            return await self.async_step_camera_pick()

        errors = {}

        if user_input is not None:
            # 中国区专用：固定使用 api.ys7.com，不提供地区选择
            user_input[CONF_URL] = CHINA_URL
            await self.async_set_unique_id(user_input[CONF_USERNAME])
            self._abort_if_unique_id_configured()
            self.auth_input = dict(user_input)

            return await self._async_validate_cloud_auth(user_input)

        data_schema = self._cloud_auth_schema()

        return self.async_show_form(
            step_id="user", data_schema=data_schema, errors=errors
        )

    @callback
    def _cloud_entries(self) -> list:
        """Return configured cloud account entries."""
        return [
            item
            for item in self._async_current_entries()
            if item.data.get(CONF_TYPE) == ATTR_TYPE_CLOUD
        ]

    @callback
    def _configured_camera_serials(self) -> set[str]:
        """Return serials of cameras that already have their own entry."""
        return {
            item.unique_id
            for item in self._async_current_entries()
            if item.data.get(CONF_TYPE) == ATTR_TYPE_CAMERA and item.unique_id
        }

    @callback
    def _available_cameras(self) -> dict[str, dict]:
        """Return serial -> coordinator data for cameras not added yet."""
        configured = self._configured_camera_serials()
        for item in self._cloud_entries():
            coordinator = getattr(item, "runtime_data", None)
            data = getattr(coordinator, "data", None)
            if not data:
                continue
            return {
                serial: info
                for serial, info in data.items()
                if serial not in configured
            }
        return {}

    async def async_step_camera_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick one of the account cameras to add."""
        available = self._available_cameras()

        if user_input is not None:
            serial = user_input[ATTR_SERIAL]
            if serial == CONF_MANUAL_CAMERA:
                return await self.async_step_camera_manual()
            self.camera_serial = serial
            self.ip_address = (available.get(serial) or {}).get("local_ip") or ""
            return await self.async_step_camera_creds()

        if not available:
            # 拿不到设备列表（例如集成尚未加载）时，退回手动输入
            return await self.async_step_camera_manual()

        choices = {
            serial: f"{serial}（{info.get('local_ip') or '未知 IP'}）"
            for serial, info in available.items()
        }
        choices[CONF_MANUAL_CAMERA] = "手动输入序列号和 IP"

        return self.async_show_form(
            step_id="camera_pick",
            data_schema=vol.Schema({vol.Required(ATTR_SERIAL): vol.In(choices)}),
        )

    async def async_step_camera_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter the serial and local IP of a camera by hand."""
        errors: dict[str, str] = {}

        if user_input is not None:
            self.camera_serial = user_input[ATTR_SERIAL].strip()
            self.ip_address = user_input[CONF_IP_ADDRESS].strip()
            return await self.async_step_camera_creds()

        return self.async_show_form(
            step_id="camera_manual",
            data_schema=vol.Schema(
                {
                    vol.Required(ATTR_SERIAL): str,
                    vol.Required(CONF_IP_ADDRESS): str,
                }
            ),
            errors=errors,
        )

    async def async_step_camera_creds(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter RTSP credentials for the selected camera."""
        errors: dict[str, str] = {}

        if user_input is not None:
            data = {
                ATTR_SERIAL: self.camera_serial,
                CONF_IP_ADDRESS: self.ip_address,
                CONF_USERNAME: user_input[CONF_RTSP_USERNAME],
                CONF_PASSWORD: user_input[CONF_RTSP_PASSWORD],
                CONF_FFMPEG_ARGUMENTS: user_input[CONF_FFMPEG_ARGUMENTS],
            }
            await self.async_set_unique_id(self.camera_serial)
            self._abort_if_unique_id_configured()
            try:
                return await self._validate_and_create_camera_rtsp(data)
            except (InvalidHost, InvalidURL):
                errors["base"] = "invalid_host"
            except (PyEzvizError, AuthTestResultFailed):
                errors["base"] = "invalid_auth"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected exception while adding camera")
                errors["base"] = "unknown"

        cloud_options = self._cloud_entry_options()
        return self.async_show_form(
            step_id="camera_creds",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_RTSP_USERNAME,
                        default=cloud_options.get(CONF_RTSP_USERNAME)
                        or DEFAULT_CAMERA_USERNAME,
                    ): str,
                    vol.Required(
                        CONF_RTSP_PASSWORD,
                        default=cloud_options.get(CONF_RTSP_PASSWORD) or vol.UNDEFINED,
                    ): str,
                    vol.Required(
                        CONF_FFMPEG_ARGUMENTS,
                        default=cloud_options.get(CONF_FFMPEG_ARGUMENTS)
                        or DEFAULT_FFMPEG_ARGUMENTS,
                    ): str,
                }
            ),
            errors=errors,
            description_placeholders={
                ATTR_SERIAL: self.camera_serial or "",
                CONF_IP_ADDRESS: self.ip_address or "未知",
            },
        )

    async def async_step_mfa(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the MFA verification code step."""
        if self.auth_input is None:
            return await self.async_step_user()

        if user_input is not None:
            auth_input = dict(self.auth_input)
            auth_input[CONF_SMS_CODE] = user_input[CONF_SMS_CODE]
            return await self._async_validate_cloud_auth(auth_input)

        return self.async_show_mfa_form()

    @callback
    def _cloud_entry_options(self) -> dict[str, Any]:
        """Return the RTSP defaults saved on the cloud account entry."""
        for item in self._async_current_entries():
            if item.data.get(CONF_TYPE) == ATTR_TYPE_CLOUD and item.data.get(
                CONF_SESSION_ID
            ):
                return dict(item.options)
        return {}

    async def async_step_integration_discovery(
        self, discovery_info: dict[str, Any]
    ) -> ConfigFlowResult:
        """Handle a flow for discovered camera without rtsp config entry."""

        await self.async_set_unique_id(discovery_info[ATTR_SERIAL])
        self._abort_if_unique_id_configured()

        if TYPE_CHECKING:
            # A unique ID is passed in via the discovery info
            assert self.unique_id is not None
        self.context["title_placeholders"] = {ATTR_SERIAL: self.unique_id}
        self.ip_address = discovery_info[CONF_IP_ADDRESS]

        # 第一步已经填写过 RTSP 凭据时直接建条目，不再弹第二次表单
        cloud_options = self._cloud_entry_options()
        rtsp_password = cloud_options.get(CONF_RTSP_PASSWORD) or ""
        if rtsp_password:
            try:
                return await self._validate_and_create_camera_rtsp(
                    {
                        ATTR_SERIAL: self.unique_id,
                        CONF_IP_ADDRESS: self.ip_address,
                        CONF_USERNAME: (
                            cloud_options.get(CONF_RTSP_USERNAME)
                            or DEFAULT_CAMERA_USERNAME
                        ),
                        CONF_PASSWORD: rtsp_password,
                        CONF_FFMPEG_ARGUMENTS: (
                            cloud_options.get(CONF_FFMPEG_ARGUMENTS)
                            or DEFAULT_FFMPEG_ARGUMENTS
                        ),
                    }
                )
            except Exception:  # noqa: BLE001 - fall back to the manual form
                _LOGGER.warning(
                    "Automatic RTSP setup failed for camera %s, "
                    "falling back to manual credentials",
                    self.unique_id,
                    exc_info=True,
                )

        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm and create entry from discovery step."""
        errors = {}

        if user_input is not None:
            user_input[ATTR_SERIAL] = self.unique_id
            user_input[CONF_IP_ADDRESS] = self.ip_address
            try:
                return await self._validate_and_create_camera_rtsp(user_input)

            except (InvalidHost, InvalidURL):
                errors["base"] = "invalid_host"

            except EzvizAuthVerificationCode:
                errors["base"] = "mfa_required"

            except (PyEzvizError, AuthTestResultFailed):
                errors["base"] = "invalid_auth"

            except Exception:
                _LOGGER.exception("Unexpected exception")
                return self.async_abort(reason="unknown")

        cloud_options = self._cloud_entry_options()
        discovered_camera_schema = vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME,
                    default=cloud_options.get(CONF_RTSP_USERNAME)
                    or DEFAULT_CAMERA_USERNAME,
                ): str,
                vol.Required(
                    CONF_PASSWORD,
                    default=cloud_options.get(CONF_RTSP_PASSWORD) or vol.UNDEFINED,
                ): str,
                vol.Required(
                    CONF_FFMPEG_ARGUMENTS,
                    default=cloud_options.get(CONF_FFMPEG_ARGUMENTS)
                    or DEFAULT_FFMPEG_ARGUMENTS,
                ): str,
            }
        )

        return self.async_show_form(
            step_id="confirm",
            data_schema=discovered_camera_schema,
            errors=errors,
            description_placeholders={
                ATTR_SERIAL: self.unique_id,
                CONF_IP_ADDRESS: self.ip_address,
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a flow for reauthentication with password."""

        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a Confirm flow for reauthentication with password."""
        errors = {}
        entry = None

        for item in self._async_current_entries():
            if item.data.get(CONF_TYPE) == ATTR_TYPE_CLOUD:
                self.context["title_placeholders"] = {ATTR_SERIAL: item.title}
                entry = await self.async_set_unique_id(item.title)
                self.reauth_entry = entry

        if not entry:
            return self.async_abort(reason="ezviz_cloud_account_missing")

        if user_input is not None:
            user_input[CONF_URL] = entry.data[CONF_URL]
            self.auth_input = dict(user_input)
            return await self._async_validate_cloud_auth(user_input)

        data_schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=entry.title): vol.In([entry.title]),
                vol.Required(CONF_PASSWORD): str,
            }
        )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=data_schema,
            errors=errors,
        )


class EzvizOptionsFlowHandler(OptionsFlowWithReload):
    """Handle EZVIZ client options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage EZVIZ options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options_schema: dict[Any, Any] = {
            vol.Optional(
                CONF_TIMEOUT,
                default=self.config_entry.options.get(
                    CONF_TIMEOUT, DEFAULT_TIMEOUT
                ),
            ): int,
            vol.Optional(
                CONF_FFMPEG_ARGUMENTS,
                default=self.config_entry.options.get(
                    CONF_FFMPEG_ARGUMENTS, DEFAULT_FFMPEG_ARGUMENTS
                ),
            ): str,
        }

        # 云账号条目额外提供新摄像头的默认 RTSP 凭据
        if self.config_entry.data.get(CONF_TYPE) == ATTR_TYPE_CLOUD:
            options_schema[
                vol.Optional(
                    CONF_RTSP_USERNAME,
                    default=self.config_entry.options.get(
                        CONF_RTSP_USERNAME, DEFAULT_CAMERA_USERNAME
                    ),
                )
            ] = str
            options_schema[
                vol.Optional(
                    CONF_RTSP_PASSWORD,
                    default=self.config_entry.options.get(CONF_RTSP_PASSWORD, ""),
                )
            ] = str

        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(options_schema)
        )

