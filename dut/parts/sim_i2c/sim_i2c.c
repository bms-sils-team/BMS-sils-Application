/*
 * Platform part "sim_i2c" (sim_i2c.h describes it). Platform code, not drafted; no protection logic.
 */

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "gauge_smbus.h"
#include "sim_i2c.h"

typedef struct {
    uint8_t tx[SIM_I2C_FIFO_BYTES_MAX];      /* the transmit FIFO: bytes put before a phase takes them */
    uint32_t tx_level;
    uint8_t phase[SIM_I2C_TRANSFER_BYTES];   /* the bytes of the write phase under way */
    uint32_t phase_count;
    uint32_t phase_length;                   /* the bytes that write phase takes */
    uint8_t phase_address;
    int phase_stop;
    int busy;                                /* a write phase waits for bytes */
    int held;                                /* a START without a STOP since */
    int has_command;                         /* a command kept for a read phase */
    uint8_t command;
    uint8_t command_address;
    uint8_t rx[SIM_I2C_TRANSFER_BYTES];      /* the received bytes: rx_next .. rx_count - 1 wait */
    uint32_t rx_next;
    uint32_t rx_count;
    uint32_t status;                         /* SIM_I2C_NACK_ADDRESS, SIM_I2C_NACK_DATA of the last phase */
} SimI2cBus;

static SimI2cBus s_bus[SIM_I2C_BUSES];

/* ------------------------------------------------------------------ reset */

void SimI2c_McuReset(void)
{
    memset(s_bus, 0, sizeof(s_bus));
}

void SimI2c_PowerOn(void)
{
    SimI2c_McuReset();
}

static SimI2cBus *bus_of(uint32_t bus)
{
    return (bus < SIM_I2C_BUSES) ? &s_bus[bus] : NULL;
}

/* ------------------------------------------------------------------ phases */

static void drop_phase(SimI2cBus *b)
{
    b->busy = 0;
    b->phase_count = 0U;
    b->phase_length = 0U;
}

/* a write phase has all its bytes: a command kept for a read, or a write to the gauge */
static void end_write(SimI2cBus *b)
{
    uint32_t n = b->phase_count;

    drop_phase(b);
    b->has_command = 0;
    if ((n == 1U) && (b->phase_stop == 0)) {
        b->has_command = 1;
        b->command = b->phase[0];
        b->command_address = b->phase_address;
    } else if (n != 0U) {
        if (GaugeSmbus_Write(b->phase_address, b->phase[0], &b->phase[1], n - 1U) != GAUGE_SMBUS_OK) {
            b->status = SIM_I2C_NACK_DATA;
        }
    } else {
        /* the address alone: the gauge acknowledges it */
    }
    if (b->phase_stop != 0) {
        b->held = 0;
        b->has_command = 0;
    }
}

/* the bytes of the transmit FIFO a write phase takes when it begins */
static void take_fifo(SimI2cBus *b)
{
    uint32_t n = 0U;
    uint32_t i;

    while ((n < b->tx_level) && (b->phase_count < b->phase_length)) {
        b->phase[b->phase_count] = b->tx[n];
        ++b->phase_count;
        ++n;
    }
    for (i = n; i < b->tx_level; ++i) {
        b->tx[i - n] = b->tx[i];
    }
    b->tx_level -= n;
}

/* a read phase: the bytes of the gauge for the command kept at this address, behind those not taken yet */
static void read_phase(SimI2cBus *b, uint32_t length)
{
    uint32_t waiting = b->rx_count - b->rx_next;
    uint32_t i;

    for (i = 0U; i < waiting; ++i) {
        b->rx[i] = b->rx[b->rx_next + i];
    }
    b->rx_next = 0U;
    b->rx_count = waiting;
    if ((b->has_command == 0) || (b->command_address != b->phase_address) ||
        (length > (SIM_I2C_TRANSFER_BYTES - waiting))) {
        b->status = SIM_I2C_NACK_DATA;
    } else if (GaugeSmbus_Read(b->phase_address, b->command, &b->rx[waiting], length) != GAUGE_SMBUS_OK) {
        b->status = SIM_I2C_NACK_DATA;
    } else {
        b->rx_count = waiting + length;
    }
    b->has_command = 0;
    if (b->phase_stop != 0) {
        b->held = 0;
    }
}

int SimI2c_Start(uint32_t bus, uint32_t address_7bit, int read, uint32_t length, int start, int stop)
{
    SimI2cBus *b = bus_of(bus);

    if (b == NULL) {
        return -1;
    }
    b->status = 0U;
    if (start == 0) {
        if (length != 0U) {                 /* a phase that goes on without a START is not modelled */
            b->status = SIM_I2C_NACK_DATA;
        } else if (stop != 0) {             /* a STOP alone */
            drop_phase(b);
            b->has_command = 0;
            b->held = 0;
        } else {
            /* nothing */
        }
        return 0;
    }
    drop_phase(b);                          /* a START: a write phase that waits for bytes is dropped */
    b->held = 1;
    b->phase_stop = (stop != 0) ? 1 : 0;
    b->phase_address = (uint8_t)(address_7bit & 0x7FU);
    if (address_7bit != GAUGE_SMBUS_ADDRESS_7BIT) {
        b->status = SIM_I2C_NACK_ADDRESS;
        b->has_command = 0;
        if (b->phase_stop != 0) {
            b->held = 0;
        }
        return 0;
    }
    if (read != 0) {
        read_phase(b, length);
        return 0;
    }
    if (length > SIM_I2C_TRANSFER_BYTES) {
        b->status = SIM_I2C_NACK_DATA;
        b->has_command = 0;
        if (b->phase_stop != 0) {
            b->held = 0;
        }
        return 0;
    }
    b->phase_length = length;
    take_fifo(b);
    if (b->phase_count >= b->phase_length) {
        end_write(b);
    } else {
        b->busy = 1;
    }
    return 0;
}

/* ------------------------------------------------------------------ the firmware's side */

uint32_t SimI2c_TxPut(uint32_t bus, const uint8_t *data, uint32_t size, uint32_t depth)
{
    SimI2cBus *b = bus_of(bus);
    uint32_t room;
    uint32_t n = 0U;

    if ((b == NULL) || (data == NULL) || (depth == 0U)) {
        return 0U;
    }
    if (depth > SIM_I2C_FIFO_BYTES_MAX) {
        depth = SIM_I2C_FIFO_BYTES_MAX;
    }
    if (b->busy != 0) {                     /* the write phase takes the bytes as they come */
        room = b->phase_length - b->phase_count;
        if (room > depth) {
            room = depth;
        }
        while ((n < size) && (n < room)) {
            b->phase[b->phase_count] = data[n];
            ++b->phase_count;
            ++n;
        }
        if (b->phase_count >= b->phase_length) {
            end_write(b);
        }
        return n;
    }
    room = (b->tx_level < depth) ? (depth - b->tx_level) : 0U;
    while ((n < size) && (n < room)) {
        b->tx[b->tx_level] = data[n];
        ++b->tx_level;
        ++n;
    }
    return n;
}

uint32_t SimI2c_RxLevel(uint32_t bus)
{
    SimI2cBus *b = bus_of(bus);

    return (b != NULL) ? (b->rx_count - b->rx_next) : 0U;
}

uint8_t SimI2c_RxGet(uint32_t bus)
{
    SimI2cBus *b = bus_of(bus);
    uint8_t byte;

    if ((b == NULL) || (b->rx_next >= b->rx_count)) {
        return 0U;
    }
    byte = b->rx[b->rx_next];
    ++b->rx_next;
    return byte;
}

uint32_t SimI2c_Status(uint32_t bus)
{
    SimI2cBus *b = bus_of(bus);

    if (b == NULL) {
        return 0U;
    }
    return ((b->busy != 0) ? SIM_I2C_BUSY : 0U) | ((b->held != 0) ? SIM_I2C_HELD : 0U) | b->status;
}

void SimI2c_TxFlush(uint32_t bus)
{
    SimI2cBus *b = bus_of(bus);

    if (b != NULL) {
        b->tx_level = 0U;
    }
}

void SimI2c_RxFlush(uint32_t bus)
{
    SimI2cBus *b = bus_of(bus);

    if (b != NULL) {
        b->rx_next = 0U;
        b->rx_count = 0U;
    }
}
