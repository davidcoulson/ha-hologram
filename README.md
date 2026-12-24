# Hologram for Home Assistant

Data usage and status of your [Hologram](https://www.hologram.io) SIMs in Home Assistant. Each SIM
is a device, named as in the Hologram dashboard, and SIMs you add later appear on their own.

This is an unofficial integration, not made or endorsed by Hologram. The Hologram name and logo
belong to Hologram and are not covered by this repository's license.

It only reads from Hologram: it cannot pause a SIM, change a plan or send an SMS.

## Entities

| Entity | |
| --- | --- |
| Data used | Data used in this billing period, **including the session that is still open** |
| Last usage report | When the carrier last reported usage |
| Status | The SIM's state as Hologram names it, such as `LIVE` or `PAUSED-USER` |
| Network | The network it last used |
| Last connected | When its last session started |
| Billing period end | When the total starts over |
| Data limit | The data limit Hologram lists for the SIM |
| Connected | Whether its last data session is still open, as far as Hologram knows |
| Radio type | The radio technology of its last session |
| Modem | The modem the SIM is in, which Hologram looks up from the IMEI |
| IMEI | The modem's serial number; it changes when the SIM moves to another modem |
| Location | Roughly where the SIM is, **off until you turn it on** |

### Location

Turn on the **Location** entity on the SIM's device page to see the SIM on the map. It is
approximate, with the accuracy Hologram gives, and Hologram does not say how old it is.

### Usage per hour

**Data used** has long-term statistics, so a *Statistics graph* card with the period set to
*Hour* and the type set to *Change* shows the data used in each hour, with no helper.

The integration asks every 15 minutes, but carriers report usage in steps, sometimes hours apart.
An hour without a report shows nothing, and the next report puts all of it in one hour. The *Last
usage report* sensor tells you how fresh the total is.

## Install

1. Add this repository to the Marketplace (HACS) as a custom repository of type *Integration* and
   download it, or copy `custom_components/hologram` into your `custom_components` folder.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Hologram** and enter an API key from
   your account settings in the [Hologram dashboard](https://dashboard.hologram.io).

One key covers every organization the account can see. If Hologram stops accepting the key, Home
Assistant asks for a new one.

To remove it, delete the entry under **Settings → Devices & services → Hologram**.

## Updates without a restart

After an update downloads, run the action `hologram.reload_code` instead of restarting. See
[ha-hot-reload](https://github.com/davidcoulson/ha-hot-reload).

If you are updating from 2026.12.24.2 or older, restart Home Assistant this once. The reload code in
those versions cannot add new kinds of entities and gives new sensors the wrong entity IDs.

## When something is missing

- **Data used is unknown, the other sensors work:** the API key's user may not see billing in that
  organization. The log names the SIM.
- **A SIM was renamed in Hologram:** the new name shows after you reload the integration.
- **A SIM left the account:** its sensors become unavailable, and you can delete the device from
  its page. If the SIM comes back after that, reload the integration.

## Development

```bash
uvx --python 3.14 --with-requirements requirements_test.txt pytest
scripts/lint
```
