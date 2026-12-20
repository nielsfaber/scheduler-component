"""Config flow for the Scheduler component."""
import secrets

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from . import const


class SchedulerConfigFlow(config_entries.ConfigFlow, domain=const.DOMAIN):
    """Config flow for Scheduler."""

    VERSION = 2

    async def async_step_user(self, user_input=None):
        """Handle a flow initialized by the user."""

        # Only a single instance of the integration
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        id = secrets.token_hex(6)

        await self.async_set_unique_id(id)
        self._abort_if_unique_id_configured(updates=user_input)

        return self.async_create_entry(title="Scheduler", data={})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Get the options flow for this handler."""
        return SchedulerOptionsFlow()


class SchedulerOptionsFlow(config_entries.OptionsFlow):
    """Options for Scheduler."""

    async def async_step_init(self, user_input=None):
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        const.CONF_ADMIN_ONLY,
                        default=self.config_entry.options.get(
                            const.CONF_ADMIN_ONLY, False
                        ),
                    ): bool,
                }
            ),
        )
