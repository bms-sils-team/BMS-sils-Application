# LG Chem INR21700 M50T specification reference

Source document: LG Chem, *INR21700 M50T Product Specification*, Rev. 0, 2018-07-16 (cited in
`docs/references.md`, section 1).

## Document handling

- The PDF is not part of this repository. It was kept here from 2026-11-02 and removed from the
  repository's files on 2026-12-14, before the repository was made public: its pages carry LG Chem's
  "CONFIDENTIAL" marking. The document stays cited; this page keeps only the values the platform uses.
- Document number: `LRB-PS-CY18.2Wh-M50T`
- Date / revision: 2018-07-16 / Rev. 0
- Model: LG Chem INR21700 M50T 18.2 Wh

## What the platform takes from the document

Only these values. Everything else of the cell model comes from public measurement data: the
identified stages S1 to S7 (`docs/identification_m50t.md`, data in `docs/references.md`, section 2).

- the operating limits, a maximum charge voltage of 4.20 V and a minimum discharge voltage of 2.50 V,
  and the protection references 4.25 V and 2.00 V (outcome bounds of the checks, not trip levels);
- the continuous charge and discharge current limits per temperature region, with those regions
  (below);
- for the datasheet baseline S0 only: the nominal energy and voltage (18.2 Wh at 3.63 V, taken as
  5.0 Ah) and the initial AC impedance;
- for the thermal model: the maximum weight of a cell. Its diameter and height are the nominal 21700
  format, not values of this document.

| Item | Specification | Source page | Used in |
|---|---:|---:|---|
| Nominal energy | 18.2 Wh | 4 | S0 baseline (`engine/+bms_engine/m50t_cell_params.m`) |
| Nominal voltage | 3.63 V | 4 | S0 baseline |
| Maximum charge voltage | 4.20 V | 4 | requirement set, `bms_core/recommend.py`, S0 |
| Over-voltage protection reference | 4.25 V | 4 | outcome bound of the requirement set, `bms_core/recommend.py` |
| Minimum discharge voltage | 2.50 V | 4 | requirement set, `bms_core/recommend.py`, S0 |
| Under-voltage protection reference | 2.00 V | 5 | outcome bound of the requirement set, `bms_core/recommend.py` |
| Initial AC impedance | <= 25 mOhm at 1 kHz after standard charge | 7 | S0 baseline |
| Maximum weight | 70.0 g, tentative | 5 | thermal model (`engine/thermal/m50t_thermal.json`) |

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

