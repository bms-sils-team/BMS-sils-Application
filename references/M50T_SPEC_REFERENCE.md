# LG Chem INR21700 M50T specification reference

Source document: `LG_Chem_INR21700_M50T_Product_Specification_2018-07-16_Rev0.pdf`

## Document handling

- The PDF is kept in this repository next to this summary. The team uses a copy that is
  publicly available on the web; the project lead approved committing it on 2026-11-02.
  Its pages still carry LG Chem's original "CONFIDENTIAL" marking.
- Document number: `LRB-PS-CY18.2Wh-M50T`
- Date / revision: 2018-07-16 / Rev. 0
- Model: LG Chem INR21700 M50T 18.2 Wh

## Key cell values

| Item | Specification | Source page |
|---|---:|---:|
| Nominal energy | 18.2 Wh | 4 |
| Minimum energy | 17.6 Wh | 4 |
| Nominal voltage | 3.63 V | 4 |
| Standard charge | 0.3C (1.455 A), CC/CV 4.20 V, 50 mA cutoff | 4, 6 |
| Maximum charge voltage | 4.20 V | 4 |
| Over-voltage protection reference | 4.25 V | 4 |
| Minimum discharge voltage | 2.50 V | 4 |
| Under-voltage protection reference | 2.00 V | 5 |
| Standard discharge | 0.2C (0.970 A) to 2.50 V | 5, 6 |
| Initial AC impedance | <= 25 mOhm at 1 kHz after standard charge | 7 |
| Maximum weight | 70.0 g, tentative | 5 |

## Continuous-current limits by temperature

### Single cell

| Direction | Temperature | Continuous current |
|---|---:|---:|
| Charge | 0 to 25 degC | 1.455 A (0.3C) |
| Charge | 25 to 45 degC | 3.395 A (0.7C) |
| Discharge | -20 to 10 degC | 2.425 A (0.5C) |
| Discharge | 10 to 25 degC | 14.550 A (3.0C) |
| Discharge | 25 to 55 degC | 7.275 A (1.5C) |

### Ideal 1S4P scaling for SIL demonstrations

The values below are only `single-cell limit x 4`. They assume equal branch
current sharing and do not include connection resistance, cell mismatch,
thermal gradients, ageing, sensing error, or engineering derating.

| Direction | Temperature | Ideal 1S4P continuous current |
|---|---:|---:|
| Charge | 0 to 25 degC | 5.82 A |
| Charge | 25 to 45 degC | 13.58 A |
| Discharge | -20 to 10 degC | 9.70 A |
| Discharge | 10 to 25 degC | 58.20 A |
| Discharge | 25 to 55 degC | 29.10 A |

## How to use this document in the SIL project

1. Treat 4.20 V and 2.50 V as stated operating limits, while 4.25 V and
   2.00 V are separate protection-reference values in the document.
2. Do not copy those values directly into final COV/CUV Trip settings without
   accounting for voltage-sensor error, model error, delay overshoot,
   hysteresis, temperature, ageing, and the intended BMS safety concept.
3. The specification does not define COV/CUV Recovery voltage or qualification
   delay. Those remain BMS requirements and must be justified separately.
4. OCC/OCD cannot use one temperature-independent cell current limit. Select
   the applicable temperature region, scale by parallel count, then apply
   current-sharing and engineering derating before proposing a Trip value.
5. The current PoC settings (40 A Trip, 5 A Recovery) are synthetic structural
   test values. They are not claimed to be M50T protection limits.
6. For an Ns x Np model, voltage protection remains per series group; ideal
   pack current capability scales primarily with Np, not Ns.

## Traceability note

Before replacing any illustrative constants in the C Caller models, record:

- source document and page;
- cell temperature and pack configuration;
- sensor/model tolerance and derating assumption;
- Trip threshold and delay;
- Recovery threshold and delay;
- whether the value is an operating limit, a software warning, or a final
  protection cutoff.

