/*
 * Platform part "sim_serial" (sim_serial.h describes it). Platform code, not drafted; no protection logic.
 */

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "sim_serial.h"

typedef struct {
    uint32_t key;
    uint32_t writes;
    uint32_t bytes;
    uint32_t last_ms;
    uint8_t kept[SIM_SERIAL_KEEP];          /* a ring of the last bytes */
    uint32_t next;                          /* the slot the next byte goes to */
    uint32_t count;                         /* bytes in the ring */
} SimSerialChannel;

static SimSerialChannel s_channels[SIM_SERIAL_CHANNELS];
static uint32_t s_channel_count;
static uint32_t s_lost;
static uint32_t s_now_ms;

void SimSerial_LogClear(void)
{
    memset(s_channels, 0, sizeof(s_channels));
    s_channel_count = 0U;
    s_lost = 0U;
}

void SimSerial_PowerOn(void)
{
    SimSerial_LogClear();
    s_now_ms = 0U;
}

void SimSerial_SetTimeMs(uint32_t now_ms)
{
    s_now_ms = now_ms;
}

static SimSerialChannel *channel_of(uint32_t key)
{
    uint32_t i;

    for (i = 0U; i < s_channel_count; ++i) {
        if (s_channels[i].key == key) {
            return &s_channels[i];
        }
    }
    if (s_channel_count >= SIM_SERIAL_CHANNELS) {
        return NULL;
    }
    memset(&s_channels[s_channel_count], 0, sizeof(SimSerialChannel));
    s_channels[s_channel_count].key = key;
    ++s_channel_count;
    return &s_channels[s_channel_count - 1U];
}

uint32_t SimSerial_Write(uint32_t key, const uint8_t *data, uint32_t length)
{
    SimSerialChannel *ch;
    uint32_t i;

    if ((data == NULL) && (length != 0U)) {
        return 0U;
    }
    ch = channel_of(key);
    if (ch == NULL) {
        ++s_lost;
        return length;
    }
    ++ch->writes;
    ch->bytes += length;
    ch->last_ms = s_now_ms;
    for (i = 0U; i < length; ++i) {
        ch->kept[ch->next] = data[i];
        ch->next = (ch->next + 1U) % SIM_SERIAL_KEEP;
        if (ch->count < SIM_SERIAL_KEEP) {
            ++ch->count;
        }
    }
    return length;
}

static const SimSerialChannel *at(uint32_t channel)
{
    return (channel < s_channel_count) ? &s_channels[channel] : NULL;
}

uint32_t SimSerial_LogChannels(void)
{
    return s_channel_count;
}

uint32_t SimSerial_LogKey(uint32_t channel)
{
    const SimSerialChannel *ch = at(channel);
    return (ch != NULL) ? ch->key : 0U;
}

uint32_t SimSerial_LogWrites(uint32_t channel)
{
    const SimSerialChannel *ch = at(channel);
    return (ch != NULL) ? ch->writes : 0U;
}

uint32_t SimSerial_LogBytes(uint32_t channel)
{
    const SimSerialChannel *ch = at(channel);
    return (ch != NULL) ? ch->bytes : 0U;
}

uint32_t SimSerial_LogLastMs(uint32_t channel)
{
    const SimSerialChannel *ch = at(channel);
    return (ch != NULL) ? ch->last_ms : 0U;
}

uint32_t SimSerial_LogKept(uint32_t channel)
{
    const SimSerialChannel *ch = at(channel);
    return (ch != NULL) ? ch->count : 0U;
}

uint32_t SimSerial_LogByte(uint32_t channel, uint32_t index)
{
    const SimSerialChannel *ch = at(channel);
    uint32_t oldest;

    if ((ch == NULL) || (index >= ch->count)) {
        return 0U;
    }
    oldest = (ch->next + SIM_SERIAL_KEEP - ch->count) % SIM_SERIAL_KEEP;
    return (uint32_t)ch->kept[(oldest + index) % SIM_SERIAL_KEEP];
}

uint32_t SimSerial_LogLost(void)
{
    return s_lost;
}
