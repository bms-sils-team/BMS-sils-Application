/*
 * Gauge IC + host MCU example with SMBus, firmware part: driver for the gauge IC.
 *
 * It reads the gauge over SMBus with the commands of the Smart Battery Data set and writes the
 * manufacturer-access words that switch both FETs off or release them. Command codes, bit positions and
 * the two-word FET shutdown sequence are those of the TI BQ41Z50 (technical reference manual SLUUCP8A:
 * chapter 16 for the commands and the status bits, section 5.6 for the emergency FET shutdown).
 */

#ifndef GAUGE_DRV_H
#define GAUGE_DRV_H

#include <stdint.h>

#define GAUGE_SMBUS_ADDRESS     0x16U

/* Smart Battery commands */
#define GAUGE_CMD_MANUFACTURER_ACCESS   0x00U
#define GAUGE_CMD_TEMPERATURE           0x08U   /* word, 0.1 K */
#define GAUGE_CMD_CURRENT               0x0AU   /* word, signed, mA, + charge */
#define GAUGE_CMD_RELATIVE_SOC          0x0DU   /* word, percent */
#define GAUGE_CMD_SAFETY_STATUS         0x51U   /* block, 4 bytes, least significant first */
#define GAUGE_CMD_OPERATION_STATUS      0x54U   /* block, 4 bytes */
#define GAUGE_CMD_DA_STATUS_1           0x71U   /* block, cell voltages in mV, 2 bytes each */

/* SafetyStatus bits used by the host */
#define GAUGE_SAFETY_CUV    (1UL << 0)
#define GAUGE_SAFETY_COV    (1UL << 1)
#define GAUGE_SAFETY_OCC1   (1UL << 2)
#define GAUGE_SAFETY_OCD1   (1UL << 4)
#define GAUGE_SAFETY_OTC    (1UL << 12)
#define GAUGE_SAFETY_OTD    (1UL << 13)
#define GAUGE_SAFETY_UTC    (1UL << 26)
#define GAUGE_SAFETY_UTD    (1UL << 27)

/* OperationStatus bits used by the host */
#define GAUGE_OP_DSG        (1UL << 1)    /* discharge FET is on */
#define GAUGE_OP_CHG        (1UL << 2)    /* charge FET is on */
#define GAUGE_OP_EMSHUT     (1UL << 6)    /* emergency FET shutdown is active */
#define GAUGE_OP_SDV        (1UL << 10)   /* the lowest cell is below the shutdown voltage of the gauge */
#define GAUGE_OP_XDSG       (1UL << 13)   /* discharging disabled by the gauge */
#define GAUGE_OP_XCHG       (1UL << 14)   /* charging disabled by the gauge */

/* Manufacturer-access words of the emergency FET shutdown */
#define GAUGE_MAC_MFC_ENABLE        0x270CU   /* first word: enable the manual FET control */
#define GAUGE_MAC_MFC_FETS_OFF      0x043DU   /* second word, within 4 s: charge and discharge FET off */
#define GAUGE_MAC_EMSHUT_EXIT       0x23A7U   /* leave the emergency FET shutdown */

/* The values of one poll, in the units of the gauge. */
typedef struct {
    uint16_t cell_voltage_1_mv;     /* the virtual gauge reports the highest cell here */
    uint16_t cell_voltage_2_mv;     /* and the lowest cell here */
    int16_t current_ma;
    uint16_t temperature_dk;        /* 0.1 K */
    uint16_t relative_soc_pct;
    uint32_t safety_status;
    uint32_t operation_status;
} GaugeData;

/* Clears the counters of the driver. */
void GaugeDrv_Init(void);

/* Reads every value of GaugeData. Returns the number of transfers that failed; a value whose transfer
   failed keeps what it held before. */
uint32_t GaugeDrv_ReadAll(GaugeData *data);

/* Both FETs off / released. BOARD_OK or BOARD_BUS_ERROR. */
int GaugeDrv_EnterEmergencyFetShutdown(void);
int GaugeDrv_ExitEmergencyFetShutdown(void);

/* Transfers that failed since GaugeDrv_Init. */
uint32_t GaugeDrv_BusErrorCount(void);

#endif
