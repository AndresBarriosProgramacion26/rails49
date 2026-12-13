# Decoder setup: the CVs that give straight-through running on four decoders

Research of 2026-12-10 for a "decoder setup" feature. The control program does momentum and the speed-to-step mapping, so a decoder should run straight-through: no momentum, no speed table, a straight line from stop to top, no switched modes. Setup writes CVs on the main track with no read-back, then scales the top-speed CV so that full throttle is about 110% of the prototype's maximum speed. Each decoder make gets a small file. This note finds what such a file must express, for four decoders: Döhler & Haass DH05C Gen. 2 (firmware 3.13.053), Lenz Silver+ mini 10311-02, ESU LokPilot 5 micro DCC and Kato EM13. Sources are numbered at the end. "Roster" means the JMRI roster entries of the four decoders [19]. "Inference" marks a conclusion that no source states.

## Summary

| Decoder | Recognise | Top-speed CV | Start and mid | Curve and trims | Momentum and delays to clear | Keys to keep off | CVs not to write whole |
|---|---|---|---|---|---|---|---|
| Döhler & Haass DH05C Gen. 2, firmware 3.13.053 | CV8 = 97, CV7 = 53, CV261 = 52 [3][13] | CV5, 0–127, full 127. 0 is the slowest top speed, not "unused". About the same percentage per step. Regulated on back-EMF [3][4] | CV2 is an offset, 0–15, 0 = none. No CV6 [3][4] | CV48 = 0 (linear). CV66 = CV95 = 0. No CV29 bit 4, no table [3][4] | CV3 = CV4 = 0, CV63 = 0, CV124 = 0, CV154 = CV155 = 0 [3] | F4 shunting gear. F9 deceleration off when extended mapping is on [3][4] | CV29, CV27, CV60, CV137, CV144, CV33–46 |
| Lenz Silver+ mini 10311-02 | CV8 = 99, CV7 = 96 [6] | CV5, 0–255, factory 254. Meaning of 0 and 1 not stated. Regulated. Scale not stated [5][6] | CV2 0–255. CV6 0–255, factory 48. No value means linear. Mid must be rewritten when top changes [5][6] | CV29 bit 4 = 0 uses CV2, CV5, CV6. Bit 4 = 1 uses CV67–94 and ignores them. No trims [6] | CV3 = CV4 = 0. CV51 bit 7 = 0 (constant braking distance at step 0) [5][6] | F3 shunting (CV58). F4 delay off (CV59) [5][6] | CV29, CV50, CV51 |
| ESU LokPilot 5 micro DCC | CV8 = 151. CV7 = 255 in every V4 and 5 family. Product ID 16777391 in CV261–264 at CV31 = 0, CV32 = 255 [7][15] | CV5, 0–255, full 255. Meaning of 0 not stated. Scales the curve. Regulated. Proportionality not stated [7] | CV2 1–255. CV6 in 3-point mode only. Start < mid < top. Mid must be rewritten when top changes [7] | CV29 bit 4 = 0: CV2, CV5, CV6. Bit 4 = 1: CV67–94, scaled by CV2 and CV5. CV66 = CV95 = 128 or 0 [7] | CV3 = CV4 = 0, CV23 = CV24 = 0, CV254 = 0, CV27 bit 7 = 0, CV111 = 0, CV252 = 0. CV113 where a capacitor is fitted [7][15] | F3 shunting. F4 delay off. The mapping rows differ between decoders [7][19] | CV29, CV27, CV49, CV124, the mapping rows |
| Kato EM13 (Digitrax) | CV8 = 129. CV7 = 51 in JMRI, 0 in the roster. No product-ID CV [16][19] | CV5, 0–255. 0, 1 and 255 all mean 100% voltage. A voltage, with partial back-EMF control, so speed follows it only roughly [9] | CV2 0–255. CV6 0 or 1 = straight line. Top below mid: mid is used as top. Write CV6 = CV5 / 2 [9] | CV29 bit 4 = 0. CV65 = 0. CV66 = CV95 = 0 [9] | CV3 = CV4 = 0, range 0–31 [9] | F6 switching speed when CV54 bit 0 = 1. Factory off [9] | CV29, CV54, CV57, CV61 |

What decides the file format:

- The top-speed CV is not one kind of thing. On three decoders it is a linear 0–255 value. On the D&H it is a 0–127 value on a near-logarithmic scale [4]. On the Digitrax-made decoder three values mean full [9].
- Three decoders have a mid point that the decoder does not move when the top changes. The file needs a rule such as CV6 = (CV2 + CV5) / 2. No manual states that rule. It is an inference from "start < mid < top" [7] and from the Digitrax text on CV6 [9].
- Lenz and ESU also offer a 28-value table. On the ESU, CV5 scales the table [7]. On the Lenz, the table ignores CV5 [6], so a new top speed means rewriting the table.
- The D&H has no CV6, no CV29 bit 4 and no table. Its curve is one CV with eight choices [3][4].
- CV29 holds the direction and address-mode bits beside the table bit on every decoder. A whole-CV write on the main overwrites bits that cannot be read there. S-9.2.1 defines a bit write for the main [2], and the command station has a command for it [18]. No maker's manual says whether its decoder accepts a bit write on the main.
- No decoder can be identified on the main without RailCom. CV7, CV8 and the product-ID CVs can be read only on the programming track or by RailCom [6][7].
- The function keys that switch shunting mode or momentum cannot be unmapped by one fixed write on the ESU and D&H, because the mapping in use is not known on the main. The file should list them as keys the control keeps off.
- The ESU run-on of about 0.5 s is not explained by any time CV at the roster values. See section 3, question 4.

## Values in the roster entries

The values JMRI last read or wrote [19]. They show what state a decoder can be in before setup.

| CV | D&H DH05C | Lenz Silver+ mini | ESU LokPilot 5 micro DCC | Kato EM13 |
|---|---|---|---|---|
| 7 / 8 | 53 / 97 | 96 / 99 | 255 / 151 | 0 / 129 |
| 2 / 5 / 6 | 0 / 127 / none | 1 / 150 / 48 | 3 / 255 / 88 | 0 / 64 / 32 |
| 3 / 4 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 29 | 10 | 10 | 14 | 6 |
| Curve | CV48 = 5 | CV67–94 = 1, 10, 20 … 254 | CV67–94 = 1, 2, 4, 7 … 255 | CV67–94 = 0, 9, 18 … 255 |
| Trims 66 / 95 | 0 / 0 | none | 128 / 128 | 0 / 0 |
| Other | CV27 = 64, CV61 = 63, CV62 = 1, CV63 = 0, CV124 = 0, CV137 = 16, CV132 = 4, CV133 = 9, CV154 = 0 | CV50 = 0, CV51 = 0, CV58 = 4, CV59 = 8 | CV23 = CV24 = 0, CV27 = 24, CV49 = 17, CV101 = 64, CV111 = 0, CV113 = 31, CV124 = 4, CV252 = 0, CV254 = 0 | CV54 = 0, CV55 = 128, CV56 = 48, CV57 = 6, CV61 = 0, CV65 = 0 |

- Not one of the four is straight today. The D&H has curve 5 of 7. The Lenz mid point is 48 against a top of 150. The ESU mid point is 88 against a top of 255. Only the Kato has mid at half of top.

## 1. Döhler & Haass DH05C Gen. 2, firmware 3.13.053

The manual read is the current edition, "from firmware version 3.15" [3]. No D&H CV list for firmware 3.13 was found. JMRI's firmware 3.13 file marks what 3.15 added: the dwell-time use of CV63, CV60 bits 1–3 and CV101–103 [13].

### 1. Top speed

- CV5, "Control reference counter EMF", range 0–127, default 92. "The reference value for the control of the back-EMF is set of the motor at highest speed level ('0' corresponds to about 1.2V, '127' corresponds to about corresponds to about 10V back-EMF)" [3, p. 65].
- 127 is full. 0 is the slowest top speed and still a working value: "Selbst bei der Einstellung CV05 = 0 wird das Fahrzeug bei Fahrstufe 1 langsamer fahren als bei höchster Fahrstufe" (even at CV05 = 0 the vehicle runs slower at step 1 than at the top step) [4].
- The scale is not linear: "Durch die annähernd logarithmische Kennlinie ist sichergestellt, dass sich von einer Stufe zur nächsten in etwa dieselbe prozentuale Zunahme der Höchstgeschwindigkeit einstellt" (the near-logarithmic curve gives about the same percentage increase in top speed from one step to the next) [4].
- Speed is regulated on back-EMF and does not depend on track voltage: "Es spielt deshalb keine Rolle, ob Sie mit 12, 14, 16 oder 18 Volt am Gleis fahren – der Motor wird bei gleichen Bedingungen (Fahrstufe, Höchstgeschwindigkeit usw.) gleich schnell drehen" [4]. Load control cannot be switched off [4].
- Inference: from 1.2 V at 0 and 10 V at 127, one step is about 1.7% of top speed, and a speed ratio r needs about ln(r) / 0.0167 steps. Halving the top speed is about 42 steps. D&H gives no formula, so this needs a measurement.

### 2. Start and mid

- CV2, "Offset for counter-EMF setpoint at speed level 1. This can be used to specify a higher speed for speed level 1", range 0–15, default 0 [3, p. 65].
- There is no CV6: "Die anderen, von den Decodern der Mitbewerber gewohnten, CV06, CV67-CV94 oder CV29 Bit 4 existieren bei unseren Decodern nicht" [4].
- No constraint between CV2 and CV5 is stated. A change of CV5 needs no other write.

### 3. Speed table and curve

- CV48, "Characteristic curve for back EMF. Deflection of speed step characteristic, 0 = straight ... 7 = strongly curved", range 0–7, default 5 [3, p. 69; Supplement 2 p. 104]. Write CV48 = 0.
- "Eine frei konfigurierbare Kennlinie kann bei unseren Decodern nicht eingestellt werden" (no free table) [4]. The CV29 table lists bits 0, 1, 2, 3 and 5 only [3, p. 68].
- CV66 forward trim and CV95 backward trim: "0 = deactivated, smaller 128 = reduction, higher 128 = enhancement of the speed", default 0 [3, p. 72].
- The decoder always has 127 internal steps, whatever the step mode: "Die externe Fahrstufe 1 von 14, 1 von 28 oder 1 von 126 entspricht somit immer der internen Fahrstufe 1 von 127" [4].

### 4. Momentum and delays

- CV3 and CV4: "The value corresponds to the time in seconds", range 0–255, default 3 [3, p. 65].
- CV63, start delay: "an additional waiting time before the decoder starts moving (100 ms each)", default 0. CV124 picks the keys F1–F8 that switch it, default 0 [3, pp. 71, 74].
- CV154 and CV155, brake ramp: "0 = deactivated", default 0 [3, p. 78]. It acts on entering a brake section [3, Supplement 5 p. 111].
- CV27, brake settings, default 64 (Selectrix brake diode). Asymmetry (ABC) is bits 0 and 1, DC braking is bits 4 and 5, both off by default [3, pp. 68, 81]. CV123 sets the slow-approach speed.
- CV62, "Shunting gear deceleration (as CV03)", default 1, applies in shunting gear [3, p. 71].
- CV50 picks the regulator: "0 = defined by CV56 - CV59, 1 = hard, 2 = soft, 3 = very soft", default 2 [3, p. 69]. No response time is stated.
- CV23 and CV24 are not in the CV list [3, pp. 65–80].
- Energy storage units are named (SP05A, SP16A), with no run-on time CV in this manual [3, Supplement 8 p. 114]. CV144 bit 1 is "Immediate starting after current interruption" [3, p. 76].

### 5. Switched modes

- Normal mapping (CV137 bit 4 = 0, the default): each of CV33–46 is a mask of outputs, and "Value 128 operates the shunting gear" [3, Supplement 1 p. 102]. CV38 (F4) defaults to 128, so F4 is the shunting gear [3, p. 69]. D&H's default mapping table for DCC lists key 4 as "Rangiergang" [4]. There is no momentum-off key in normal mapping.
- Extended mapping (CV137 bit 4 = 1): CV132 "Function mapping shunting gear", default 4, and CV133 "Function mapping deceleration off", default 9. "0 = deactivated, 1 … 28 = F1 … F28, 29 = F0" [3, p. 74]. Supplement 1 names these CVs differently from the CV table (it gives CV133 for the low beam and for the delays) [3, p. 102].
- The shunting gear runs at the top speed in CV61, range 0–127, default 63 [3, p. 71].
- The roster has CV137 = 16, CV132 = 4, CV133 = 9 and CV38 = 0: F4 is shunting gear and F9 switches deceleration off [19].
- CV401–412 can swap function keys [3, pp. 79–80].
- Which mapping is in use cannot be read on the main. Keys to keep off: F4 and F9.

### 6. Other modes

- CV29: bit 0 direction, bit 1 "14 speed steps" or "28/126 speed steps", bit 2 "Analog operation allowed", bit 3 "Check back allowed", bit 5 long address. Default 14 [3, p. 68].
- CV19 consist address: "0, 128 = deactivated" [3, p. 67].
- A CV1 value from 128 on restricts the decoder to Märklin-Motorola: "DCC operation is no longer possible" [3, p. 63]. CV112 is "Speed reduction analog" [3, p. 72].
- "Programming On The Main: yes" [3, p. 63]. The manual lists no CV that needs the programming track. Not stated per CV.

### 7. Identification

- CV8 = 97. CV7 is the last part of the firmware version: "53 = 3.13.053", "50 = 3.12.050", "95 = 3.14.095", "16 = 3.15.016" [3, p. 65].
- CV260 = 97. CV261 is the decoder number: "DH05C=52, DH10C=102, DH12A=120 …". CV262 is the version number, CV264 the revision number, CV263 and CV265 dates [3, p. 79].
- CV261 and CV262 are valid only when CV7 is between 10 and 129 [4].
- The roster has CV7 = 53, CV261 = 52, CV262 = 3, CV264 = 13, CV265 = 53 [19].
- JMRI matches this decoder on CV7 = 53 and product ID 52. "DH05C" and "DH05C Gen. 2" carry the same two values, so the generation cannot be told from CVs [13].

## 2. Lenz Silver+ mini NEM651 10311-02

Two Lenz documents apply: the decoder's own sheet [5] and the handbook for all "plus" decoders [6]. Lenz counts bits 1–8 and prints the NMRA number in brackets, as in "5 (4)" [5, p. 35]. This note uses NMRA numbers.

### 1. Top speed

- CV5, "Maximum speed", range 0–255, ex-works 254 [5, p. 35]. The handbook's example of the factory curve has CV5 = 255 [6, §11 p. 34].
- The meaning of 0 and 1 is not stated.
- The decoder regulates speed: "Eine gewählte Geschwindigkeit wird also (im Rahmen des technisch möglichen) konstant gehalten, unabhängig davon, ob die Belastung größer oder kleiner ist" [6, §7 p. 24]. Whether top speed is proportional to CV5 is not stated.
- CV50 bit 5 (the EMF divider) raises the top speed a decoder can reach [6, §7.4 p. 26].

### 2. Start and mid

- CV2 "Minimum starting voltage", 0–255, ex-works 1. CV6 "Mid speed Vmid", 0–255, ex-works 48 [5, pp. 34–35].
- "Der Decoder errechnet aus den drei Werten automatisch eine knickfreie Geschwindigkeitskurve" (the decoder computes a curve without a kink from the three values) [6, §11 p. 34]. The factory example is CV2 = 0, CV5 = 255, CV6 = 60, a curve that bends upward.
- Constraint: "Wenn Sie also die mittlere Geschwindigkeit niedriger wählen als die minimale, dann wird Ihre Lok im mittleren Fahrstufenbereich langsamer fahren als im unteren" [6, §11 p. 35]. Nothing is said about mid above top.
- "Der Wert 255 in der CV 2 ergibt bei Fahrstufe 1 die maximale Geschwindigkeit" [6, p. 35].
- No value of CV6 is said to mean "not used" or linear. Inference: a straight line needs CV6 = (CV2 + CV5) / 2, rewritten each time CV5 changes. Whether the smoothed curve is then straight is not stated.

### 3. Speed table

- CV29 bit 4: "0 werkseitige Geschwindigkeitskennlinie wird verwendet. 1 selbstprogrammierte Geschwindigkeitskennlinie wird verwendet" [6, §8 p. 27].
- With the table on, "haben die Einstellungen von CV2, CV5 und CV6 keine Auswirkung" [6, §12 p. 36]. The table is CV67–94. Its factory values are 1, 10, 20, 29 … 246, 255, which is close to a straight line [6, p. 36]. In 128-step mode the decoder interpolates [6, p. 36].
- The CV list has no CV66 or CV95 trim [5, pp. 34–40].
- So there are two ways to a straight line. With bit 4 = 0, write CV2, CV5 and a CV6 that follows CV5. With bit 4 = 1, write 28 values, and write them again for each new top speed.

### 4. Momentum and delays

- CV3 and CV4, 0–255, "0 (keine Verzögerung)". No unit is given [6, §10 p. 32]. Ex-works 6 and 5 [5, p. 34].
- Constant braking distance, CV51 bit 7: "Constant braking distance with speed step 0 activated". The distance is CV52, ex-works 50 [5, p. 38]. "Beim Übergang von einer beliebigen Fahrstufe zur Fahrstufe 0 … legt die Lok / der Zug einen einstellbaren, festgelegten Bremsweg zurück" [6, §13.2 p. 38]. With this bit set, a stop command runs on for the set distance. It must be 0.
- CV51 also holds ABC (bit 1), constant braking distance with ABC (bit 0), push-pull (bits 3 and 4) and stopping on DC (bit 5). Ex-works 0 [5, pp. 37–38].
- With analog operation off (CV29 bit 2 = 0) a DC section brakes the decoder with CV4 [6, §8.2 p. 30].
- CV50 picks one of six regulator sets, "Motortypen" 0–5, fine-tuned by CV113 and CV114 [6, §7.1 pp. 24–25]. No response time is stated.
- The energy store (USP) exists only in the Gold series [6, §19 p. 58].
- CV23 and CV24 are not in the CV list. No start delay is listed [5, pp. 34–40].

### 5. Switched modes

- Shunting speed: "The shunting speed halves the speed … Use function 3 (ex-works setting, can be altered in CV58)" [5, §5.7 p. 31].
- Delay off: "In CV59 stellen Sie ein, welche Funktion des Digitalsystems die Anfahr- und Bremsverzögerung ausschalten soll … In der Werkseinstellung ist Bit 4 für die Funktion 4 gesetzt" [6, §10.1 p. 32]. The sheet's text says CV60 for this, but its CV table and the handbook say CV59 [5, p. 29 against p. 38].
- In both CVs, bit 0 is F1 up to bit 7 for F8. Ex-works CV58 = 4 and CV59 = 8 [5, p. 38]. The roster holds the same [19].
- Inference: CV58 = 0 and CV59 = 0 leave no key for either mode. The manual shows 0 as "no ex-works setting" only for the dimming CV57 [5, p. 38].
- Keys to keep off: F3 and F4.

### 6. Other modes

- CV29: bit 0 direction, bit 1 "14 or 27" against "28 or 128" steps, bit 2 analog operation, bit 3 RailCom, bit 4 speed curve, bit 5 extended address. Ex-works 14 [5, pp. 35–36].
- CV19 multiple traction address, 0–127, ex-works 0. "When writing this CV [CV1], CV19 (multiple traction address) is automatically deleted in the decoder and Bit 6 (use of extended address) is deleted in CV29" [5, p. 34].
- On the main: "You can alter the content of CVs both through 'Programming in operational mode (PoM)' (except for CV1, CV17 and CV18) or 'Programming on the programming track'" [5, p. 34].
- Reading: "Ein Auslesen des programmierten Wertes ist aber nur auf dem Programmiergleis möglich" [6, §24.2 p. 70]. RailCom can acknowledge a programming command [6, §21 p. 61].
- Reset: "enter value 8 or 33 in CV8" [5, p. 34]. The handbook adds that the table CVs are not reset and CV29 bit 4 is cleared [6, §23 p. 68].

### 7. Identification

- CV8 = 99. CV7 gives the type: "96 Silver mini +". The same list has 90 Gold mini +, 91 Gold +, 92 Gold21 +, 93 Standard +, 95 Silver +, 98 Silver direct +, 99 Silver21 +, and 60–82 for the earlier series. The list is dated August 2009 [6, §24.1 pp. 69–70].
- CV128: "Service number (Please read out the number)" [5, p. 39]. What the number means is not stated.
- JMRI's family covers CV7 from 72 to 99 and lists 10311-01 and 10311-02 with no CV to tell them apart [14].

## 3. ESU LokPilot 5 micro DCC

The manual read is the 7th edition, May 2021, "From Decoder Firmware 5.3.128" [7]. ESU lists an 8th edition of 24.01.23 behind a download disclaimer. It was not read [8]. The roster decoder reports firmware 5.10.166 [19].

### 1. Top speed

- CV5, "Maximum speed of the engine", range 0–255, default 255 [7, p. 76]. JMRI sets the minimum to 1 [15]. What 0 or 1 mean is not stated.
- "CV 2 and CV 5 define a scale factor around which the points of the speed curve are scaled … If you wish to reduce the maximum speed you only have to reduce the value of CV 5. The decoder computes (squeezes) the speed curve in such a way that the shape of the speed curve remains despite the lower maximum speed" [7, §10.2 p. 46].
- Load control is on by default (CV49 bit 0) [7, p. 79]. CV53 "Defines the Back EMF voltage, which the motor should generate at maximum speed", default 130 [7, p. 79].
- Whether speed is proportional to CV5 is not stated. It cannot be where CV53 is set too high for the motor: "If the locomotive reaches maximum speed when the throttle is set to about three-quarter and the top third of the throttle has no influence on the speed, then you should reduce the value of CV 53" [7, §11.1.2.3 p. 53].

### 2. Start and mid

- CV2, "Sets the minimum speed of the engine", range 1–255, default 3 [7, p. 76].
- CV6: "Medium speed of the engine. Use only if 3-point speed table is enabled. For LokSound 5 DCC only." No range or default is printed [7, p. 76]. JMRI gives the DCC-only models a default of 88 [15]. The roster has 88 [19].
- "LokPilot 5 DCC, LokPilot 5 micro DCC and LokPilot 5 L DCC support the NMRA 3-point speed table via CV 2, 5 and 6 also … CV 6 corresponds with the speed at a medium speed step. Thus, you can define a 'kink' in the speed curve. This mode is active if bit 4 = 0 in CV 29" [7, §10.2.1 p. 46]. The CV table says "LokSound 5 DCC ONLY" for the same bit [7, p. 78]. The two passages disagree on which models have the mode.
- Constraint: "Selecting a mid speed that is lower than the start speed or higher than the maximum speed could lead to some erratic driving performance. Therefore always adhere to the principle: start voltage < mid speed < maximum speed" [7, pp. 46–47].
- No value of CV6 means linear. Inference: CV6 = (CV2 + CV5) / 2, rewritten when CV5 changes. With the roster values the kink is at 88 of 255.

### 3. Speed table

- CV29 bit 4: 0 is "Speed curve through CV 2, 5, 6", 16 is "Speed curve through CV 67 - 94" [7, p. 78].
- "The speed curve hast 28 values (CV 67 to 94)" and "The CVs 67 and 94 are permanently set to the values of 1 respectively 255 in this decoder. The intermediate values can be distributed at will. The speed curve can not be switched off" [7, §10.2 p. 46]. In table mode CV2 and CV5 still scale the curve, as quoted under question 1.
- CV66 forward trim and CV95 reverse trim: the value "Divided by 128 is the factor used to multiply the motor voltage". "The value 0 deactivates the trim". Default 128 [7, p. 80].
- The roster table is curved: 1, 2, 4, 7, 10 … 233, 255 [19].
- So there are two ways to a straight line. With bit 4 = 0, CV6 follows CV5. With bit 4 = 1 and CV68–93 written as a straight line once, CV5 alone sets the top (inference from the scaling passage).

### 4. Momentum and delays

- CV3 and CV4: "This value multiplied by 0.25 is the time from stop to maximum speed. For LokSound 5 DCC: The unit is 0.896 seconds." Range 0–255 [7, p. 76]. Section 10.1 says "Permitted values are 0 (no delay) to 63" [7, p. 46]. JMRI uses the 0.896 s unit for every DCC-only model [15].
- CV23 and CV24 add to or subtract from CV3 and CV4, unit 0.896 s, default 0 [7, p. 77].
- CV27 enables brake modes: ABC (bits 0, 1), ZIMO HLU (bit 2), brake on DC (bits 3, 4), Selectrix diode (bits 5, 6), and bit 7 "Loco brakes with constant brake distance if Speed=0". Default 28 [7, p. 77].
- CV254 sets a constant brake distance. "If CV 254 is set to 0, then the normal time mode … will automatically turn on." It is "only active in brake sectors" unless CV27 bit 7 is set [7, §10.5 pp. 49–50].
- CV102, brake mode exit delay, 16 ms units, default 12 [7, p. 80]. CV111, gearbox backlash: "Time as a multiple of 16 mS, for which the motor runs at minimum speed after reversing the direction", default 0 [7, p. 80].
- Start delay: "the LokPilot 5 can delay the start of the locomotive: The locomotive only starts after the time set in CV 252 (resolution: 65ms)", while the "Virtual Driving Sound" function is on [7, §12.2.2.4 p. 63]. CV124 bit 2 is "Enable prime mover startup delay" [7, p. 81].
- CV113, "Power Fail Bypass. The time that the decoder bridges via the PowerPack after an interruption of voltage. Unit: A multiple of 0.032768 sec", default 32 [7, p. 81]. "You should set a time between 0.3 and 1.0 seconds to prevent your locos from driving too far during an emergency" [7, §10.10 p. 52].
- CV124 bit 6, parking brake: "the LokPilot decoder can short circuit the motor when the locomotive is stationary". Off by default [7, §10.9 p. 51; p. 81].
- Load control is a PI regulator. CV54 is its K part. CV55 is its I part, which "Defines the momentum (inertia) of the motor" [7, p. 80]. No response time is stated.
- Load functions scale CV3 and CV4 by CV103 or CV104 over 128 [7, §10.7 p. 50]. Brake functions subtract from CV4 [7, §10.6 p. 50]. Both give 0 when CV3 = CV4 = 0.

The run-on of about 0.5 s:

- The roster has CV3 = CV4 = 0, CV23 = CV24 = 0, CV254 = 0, CV27 = 24 (bit 7 clear), CV111 = 0, CV252 = 0 [19]. At these values the manual describes no time that stretches a stop command.
- CV113 = 31 is 1.02 s of bridging. It applies only where a capacitor or PowerPack is fitted, and only to a loss of track voltage, not to a speed-0 command [7, §10.10 p. 52]. It would explain a run-on if the stop in the test cut track power or the locomotive lost contact.
- What is left is the motor itself. CV124 = 4 has the parking brake off, so nothing in the manual says the motor is braked at speed 0 [7, §10.9]. The PI regulator's stopping behaviour is not described.
- Most likely cause, as an inference: the motor and flywheel coast, with no active braking. A test is to set CV124 bit 6 and repeat the stop. The manual gives no number to confirm this.

### 5. Switched modes

- Factory keys: "F3 switches the switching gear on and off. F4 switches the acceleration and braking delay off and on" [7, §7.1 p. 36].
- "The shunting mode reduces the speed (ex factory: to about 50%) for each speed step." CV101 over 128 is the factor, default 64 [7, §10.1.2 p. 46; p. 80].
- The mapping is a table of 72 rows in indexed CVs, with "CV 31 must always have value 16" [7, §12.2.1 p. 56]. The output block of row n sits at CV32 = 8, from CV 257 + 16 (n − 1) [7, p. 58]. Its control CV N holds "Shunting Mode On" = 2, the three brake functions, the two loads and "Drivehold" = 128. Control CV O holds "Disable Acceleration&Braking times" = 8 [7, pp. 62–63].
- The manual's default table has F3 in row 9 and F4 in row 10 [7, p. 64]. The roster has the same two keys in rows 5 and 6 (CV324 = 2, CV341 = 8 at CV32 = 8) [19]. A fixed write to one row is therefore unsafe.
- Drive hold, the brake functions and the loads are on no key by default [7, p. 64].
- Keys to keep off: F3 and F4.

### 6. Other modes

- CV29: bit 0 direction, bit 1 "14 speed steps DCC" or "28 or 128 speed steps DCC", bit 2 analog operation, bit 3 RailCom, bit 4 speed curve, bit 5 long address. Default 12 [7, p. 78].
- CV49 bit 4 is automatic speed-step detection, on by default [7, §7.2.1.2 pp. 36–37; p. 79].
- CV50 selects the analog modes (AC bit 0, DC bit 1). CV125–130 set analog speeds [7, pp. 79, 82].
- CV19: "Value 0 or 128 means: consist address is disabled" [7, p. 76].
- On the main: "LokPilot decoders support all NMRA programming modes … and the mode for the main ('POM' …)". "Unfortunately, you cannot read CV values. However, with RailCom® you can read CV values on the main" [7, §8.2.1 p. 40]. No CV is listed as programming-track only. Not stated per CV.
- Two writes have side effects. "Writing value 8 in this CV [CV8] triggers a reset to factory default values" [7, p. 76]. CV54 = 0 followed by F1 starts a calibration run: "The locomotive will start running at full speed automatically" [7, §11.1.4 p. 55].

### 7. Identification

- CV8 = 151. CV7 is "Internal software version of decoder", with no values given [7, p. 76].
- JMRI's families "ESU LokPilot V4.0", "ESU LokPilot 5", "ESU LokSound V4.0" and "ESU LokSound 5" all match CV7 = 255. CV7 and CV8 cannot tell them apart [15].
- JMRI reads a four-byte product ID from CV261–264 with CV31 = 0 and CV32 = 255, low byte first. "LokPilot 5 micro DCC" is 16777391. "LokPilot 5 micro" is 16777390 [15]. The roster has 175, 0, 0, 1 in these CVs, which is 16777391 [19].
- The firmware version is on the same page: CV285–286 build, CV287 minor, CV288 major [15]. The roster has 166, 0, 10, 5 [19].
- The ESU manual does not mention product-ID CVs.

## 4. Kato EM13 (made by Digitrax)

Kato's instruction sheet for the EM13 could not be fetched [11]. What follows is the Digitrax decoder manual for Series 3 to 6 [9]. Its link to the EM13 is JMRI's: "Kato Motor Decoder EM13 made by Digitrax", in a file that includes JMRI's Digitrax Series 6 part for CV61 [16]. No maker document read here says which Digitrax series the EM13 is.

### 1. Top speed

- CV5, V-max, range 0–255, default 0. "A value of 128 applies 50% of total voltage to the motor at the highest speed step. A value of 255 applies 100% voltage at the highest speed step." "For backward compatibility, CV05 values of 000, 001 & 255 all mean 100% voltage at step 28" [9, §8.2.3 p. 42; p. 32].
- CV5 sets a voltage, not a speed. Back-EMF control is partial: CV57 defaults to 6, about 40% in the manual's table [9, §8.5 pp. 47–48]. Speed is therefore only roughly proportional to CV5.
- The first edition adds: "Some Digitrax decoders are not able to set V-max in 128 speed step mode" [10, §6.6 p. 37]. The second edition drops this note. JMRI has a CV61 bit 5, "Vstart/Vmid/Vfull in 128 step mode", that the manual does not list [16][9, p. 51].

### 2. Start and mid

- CV2, V-start, 0–255, default 0. "Each value increment represents an increase of approximately 1/2% of the total motor drive voltage" [9, §8.2.2 p. 42].
- CV6, V-mid, 0–255, default 0: "specifies an exact voltage that is applied to the motor at speed step 15" [9, §8.2.4 p. 42].
- "If a value of 00 or 01 is programmed into CV06 (V-mid), the decoder assumes a 'straight-line' throttle response curve. In this case, the decoder will run as though V-mid were set at a value of 50% of total motor voltage" [9, p. 43].
- "If V-Max is accidentally set below V-mid, the decoder will use the V-mid setting as V-max" [9, p. 42].
- "If V-start (CV02) is accidentally programmed to a CV value greater than that programmed for V-mid (CV06), the decoder will force the output voltage for all steps below the V-mid value to be fixed at the V-mid value" [9, p. 43].
- "50% of total motor voltage" leaves open what CV6 = 0 does when CV5 is below 128. Inference: write CV6 = (CV2 + CV5) / 2 and rewrite it when CV5 changes. The roster has CV5 = 64 and CV6 = 32 [19].
- With back-EMF control on, the manual advises CV2 = 0 [9, §8.5 p. 49].

### 3. Speed table and trims

- CV29 enables the 28-step table in CV67–94. Then "any V-max(CV05) or V-mid(CV06) values programmed are not used" [9, §8.3 p. 44]. The factory value 06 has the table off [9, p. 32].
- CV65 kick start: "A value of 00 turns this option OFF" [9, p. 46].
- CV66 and CV95 trims: "values of 128, 000, or 001 you will get no scaling effect". They "scale all the values used in the table" [9, pp. 44, 46]. Whether they act with the table off is not stated.
- CV54 holds switching speed, torque compensation and the decoder lock. 00 is switching speed off, torque compensation on, lock enabled [9, §8.4 pp. 46–47].
- CV55, CV56 and CV57 set back-EMF control. CV57's low digit is for the decoder's own address and its high digit for a consist. "If either digit is 00, speed stabilization is OFF" [9, §8.5 pp. 47–48].
- CV61 in the manual holds transponding and the LED or lamp choice only, values 00–03 [9, §8.7.3 p. 51]. JMRI also lists a CV61 bit 4, "F5 On disables speed compensation" [16].

### 4. Momentum and delays

- CV3 and CV4, range 0–31. "A value of 00 causes an immediate response" [9, §8.1 p. 40].
- With analog conversion off, a DC section stops the locomotive "at its programmed deceleration and acceleration values" [9, §7.2.1 p. 37].
- CV56: "lower values cause slower adaptation to the target speed" [9, p. 48]. No time is stated.
- CV23 and CV24 are not in the CV table [9, pp. 31–35]. No braking distance and no start delay are described.

### 5. Switched modes

- "Switching speed … effectively reduces the throttle's target speed by approximately 50% and reduces the effects of accel and decel programmed into the decoder by 1/4 when the user activates this mode by turning on F6" [9, §8.4 p. 46].
- It is on for CV54 = 01, 17, 65 or 81, so it is bit 0. The factory value is 00 [9, p. 47]. The roster has 0 [19].
- Key to keep off where CV54 is unknown: F6. JMRI's label for F6 on this decoder is "Switching Speed" [16].

### 6. Other modes

- CV29 factory value 06: 28/128 steps, analog conversion on, table off, two-digit address [9, pp. 31, 37–38].
- CV19 is the advanced consist address [9, §8.6 p. 50].
- On the main: "Operations mode programming allows programming of decoders while the locomotive is on the mainline" [9, §5.3 p. 29]. No CV is listed as programming-track only.
- Reset: CV8 = 8 resets all CVs, CV8 = 9 all but the table [9, §10.1 p. 66].

### 7. Identification

- CV8 = 129 [16]. JMRI has two files for this decoder. One, maker "Digitrax", family "Kato", matches CV7 = 51. The other, maker "KATO Precision Models", matches CV7 = 49 to 51 [16].
- The roster has CV7 = 0 [19]. That matches neither file. It may never have been read.
- JMRI's product ID for this model is the text "EM13", not a CV value [16]. No product-ID CV is documented.

## 5. NMRA S-9.2.2 and S-9.2.1

S-9.2.2, July 2012 [1]:

- CV2, Vstart, Recommended: "Vstart is used to define the voltage drive level used as the start voltage on the motor. The voltage drive levels shall correspond linearly to the voltage applied to the motor at speed step one, as a fraction of available rectified supply voltage. When the voltage drive level is equal to zero, there shall be zero voltage applied to the motor. When it is at maximum '11111111', the full available rectified voltage shall be applied" [1, p. 3].
- CV5, Vhigh, Optional: "Vhigh is used to specify the motor voltage drive levels at the maximum speed step. This value shall be specified as a fraction of available rectified supply voltage. When the contents of CV#5 equal '11111111', the full available rectified voltage shall be applied. Values of '00000000' or '00000001' shall indicate that Vhigh is not used in the calculation of the speed table" [1, p. 3].
- CV6, Vmid, Optional: "Vmid specifies the voltage drive level at the middle speed step. Vmid is used to generate a performance curve in the decoder that translate speed step values into motor voltage drive levels and is specified as a fraction of available rectified supply voltage. Values of 00000000 or 00000001 shall indicate that Vmid is not used in the calculation of the speed table" [1, p. 3].
- CV29 bit 4: "Speed Table: '0' = speed table set by configuration variables #2,#5, and #6, '1' = Speed Table set by configuration variables #66-#95" [1, p. 6].
- CV29 also holds bit 0 direction, bit 1 FL location (14 against 28 steps), bit 2 power source conversion, bit 3 bi-directional communications, bit 5 "'0' = one byte addressing, '1' = two byte addressing" [1, p. 6].
- "If the decoder does not support a feature contained in this table, it shall not allow the corresponding bit to be set improperly" [1, p. 6].
- CV66 and CV95 trims are "interpreted as n/128", and 0 means "not implemented". CV65 is the kick start. CV67–94 are the 28 table values [1, p. 7].
- CV19: "If the seven bit address in bits 0-6 is '0000000' the unit is not in a consist" [1, p. 4].
- The standard speaks of voltage. It says nothing of regulated speed, so 0 and 1 in CV5 and CV6 mean "not used" only where a maker follows it. Of the four, only the Digitrax manual does [9]. On the D&H, CV5 = 0 is a speed [4].

S-9.2.1, January 2025 [2]:

- The long form of the CV access instruction works on the main. It has "Verify byte", "Write byte" and "Bit manipulation" [2, §2.3.7.3 pp. 13–14].
- "Two identical packets are needed before the decoder shall modify a configuration variable" [2, p. 14].
- Bit manipulation: the data byte is "111FDBBB, where BBB represents the bit position within the CV, D contains the value of the bit to be verified or written, and F describes whether the operation is a verify bit or a write bit operation" [2, p. 14].
- "Digital Decoders shall not act on this instruction if sent to its consist address" [2, p. 13].
- A verify answers only through "the Decoder Response Transmission, if enabled" [2, p. 14]. Without RailCom there is no read on the main.
- The 128-step instruction "is used to send one of 126 Digital Decoder speed steps" and does not depend on CV29 [2, §2.3.2.1 p. 6]. CV29 bit 1 chooses between 14 and 28 steps for the basic speed packet [2, p. 7].
- While a consist is active, "the decoder will ignore any speed or direction instructions addressed to its normal locomotive address" [2, p. 5].
- The command station sends both forms on the main: `<w CAB CV VALUE>` and `<b CAB CV BIT VALUE>` [18].

## 6. JMRI decoder definitions

The files, at commit 46989be87f of 2026-12-09 [12]:

| Decoder | Definition file | Matched on |
|---|---|---|
| D&H DH05C Gen. 2 (firmware 3.13.053+) | `xml/decoders/Doehler_Haass_train_fw3.13_DH05-22B_PD05-21A.xml`, with parts in `xml/decoders/doehler_haass/` [13] | CV7 = 53, product ID 52 |
| Lenz Silver+ mini NEM651 10311-02 | `xml/decoders/Lenz_Plus_2010.xml`, with parts in `xml/decoders/lenz/` [14] | CV7 72–99 |
| ESU LokPilot 5 micro DCC | `xml/decoders/ESU_LokPilot5.xml`, with `esu/v5standardCVs.xml` and `esu/v4decoderInfoCVs.xml` [15] | CV7 = 255, product ID 16777391 |
| Kato EM13 | `xml/decoders/Digitrax_Kato_EM13.xml` (family "Kato"), and the older `xml/decoders/Kato_em13.xml` [16] | CV7 = 51, or 49–51 |

What they carry that a make file can use:

- CV numbers, bit masks, ranges and defaults. Examples: D&H CV2 0–15, CV5 0–127 default 92, CV48 0–7 default 5 [13]. ESU CV2 and CV5 minimum 1, CV6 default 88, CV113 default 32 with "Unit is 0.032768 seconds" [15].
- Standard item names: "Vstart", "Vhigh", "Vmid", "Accel", "Decel", "Speed Table Definition", "Forward Trim", "Kick Start", "EMF Enable" [13][15][16].
- Which models have a CV, by `include` and `exclude` lists. The ESU file gives CV6 and CV29 bit 4 only to the DCC-only models [15].
- The identification values: maker, CV7 range and product ID for each model, and for ESU the indexed address of the product ID [15].
- Whether the main is supported at all: `ops="yes"` on each of the four [13][14][15][16].
- Reset values for CV8 [13][15][16].

What they lack:

- Which value means off, linear or full. A range of 0–7 does not say that 0 is the straight line.
- Any relation between CVs: mid below top, or mid as a function of top.
- The scale of the top-speed CV. The D&H CV5 is a plain 0–127 number in JMRI [13].
- Which CVs are safe to write whole on the main, and any order of writes.
- The default function keys as data. They are defaults of mapping variables, or free-text labels as in the EM13 file [16].
- Side effects of a write, such as the Lenz CV1 rule or the ESU calibration run.

Where they disagree with the makers or the roster:

- ESU CV3 default: 11 in JMRI for the DCC-only models, 28 in the manual [15][7, p. 76].
- Lenz CV2 and CV5 defaults: 0 and 255 in JMRI, 1 and 254 on the sheet [14][5, pp. 34–35].
- EM13 CV7: 51 in JMRI, 0 in the roster [16][19].

Conclusion: a make file cannot be generated from these files. It must be written by hand from the maker's manual. The JMRI file is a check on CV numbers, ranges, defaults and identification values.

Licence: "JMRI is free software; you can redistribute it and/or modify it under the terms of version 2 of the GNU General Public License" [17]. Each definition file carries the same notice [13][15][16]. A make file copied or generated from them would be a work based on GPL v2 files.

## 7. What a make file must be able to express

1. How to recognise the decoder: CV8, a CV7 value or range, and optional product-ID CVs with an index (CV31, CV32) and a byte order. For ESU, CV7 and CV8 are not enough [15].
2. That recognition needs a read path. On the main there is none without RailCom [2][6][7]. The file is chosen by the user or from a programming-track read.
3. Fixed whole-CV writes, for CVs whose every bit is known: CV3 = 0, CV4 = 0, D&H CV48 = 0, ESU CV254 = 0.
4. Single-bit writes, for CVs that hold other settings. CV29 bit 4 is the main case. Others are Lenz CV51 bit 7, ESU CV27 bit 7 and Digitrax CV54 bit 0.
5. A top-speed CV with its range, the value that means full, and the meaning of the low values. Full is 127 on the D&H, 255 elsewhere. On the Digitrax-made decoder 0 and 1 also mean full [9]. On the D&H 0 is the slowest setting [4].
6. The scale of the top-speed CV: linear in voltage, linear in regulated speed, or a ratio per step. The D&H scale is near-logarithmic [4]. Where the scale is not stated, the control has to measure and correct.
7. A mid CV that follows the top by a rule, such as CV6 = (CV2 + CV5) / 2, and the constraint start < mid < top [7][9].
8. The order of the mid and top writes. Inference: when lowering the top, write mid first. When raising it, write top first. Otherwise the pair breaks the constraint between the two writes, and the Digitrax-made decoder then uses mid as top [9].
9. A table of CVs computed from the top speed, as an alternative to a mid CV. The Lenz table ignores CV5, so all 28 values follow the top [6]. The ESU table needs CV68–93 once, and CV5 then scales it [7].
10. No mid CV and no table at all, as on the D&H [4].
11. Function keys the control keeps off, with what each does: D&H F4 and F9, Lenz F3 and F4, ESU F3 and F4, Kato F6.
12. Settings that setup cannot check and the user must confirm, such as a storage capacitor with ESU CV113, or brake sections on the layout.
13. Writes that must never be sent: CV8 (reset on all four), ESU CV54 = 0 (calibration run) [7], Lenz CV1 on the main (not accepted, and it clears CV19) [5].
14. Which CVs the main accepts. Lenz excludes CV1, CV17 and CV18 [5]. The other three manuals list no exception.
15. Index CVs before a write above CV256. No straight-through write on the ESU needs them. The ESU mapping rows and product ID do [7][15].
16. The firmware the file was written for. The D&H CV set changes between 3.13 and 3.15 [13].

Whole-CV writes on the main that are unsafe:

- CV29, all four decoders. Bit 0 (direction), bit 3 (RailCom) and bit 5 (address mode) cannot be read on the main. Bit 5 follows from the address the write is sent to only when that address is above 127. A wrong bit 5 moves the decoder to another address. Use a bit write for bit 4, and for bits 1 and 2 if the step mode or analog operation is to be set [2][18].
- ESU CV27 (brake modes), CV49 (load control, speed-step detection, Motorola addresses) and CV124 (parking brake, start delay, SUSI, direction bit) [7, pp. 77–81].
- ESU function-mapping rows. The row a key uses is not fixed [19].
- Lenz CV50 (motor type, EMF divider, regulation off, drive frequency) and CV51 (ABC, push-pull, constant braking distance) [5, pp. 37–38].
- D&H CV27, CV60, CV137 and CV144, and the mapping masks CV33–46 [3].
- Digitrax CV54 (switching speed, torque compensation, decoder lock), CV57 (two digits) and CV61 [9].

How the bit write avoids it: the long-form instruction with "Bit manipulation" changes one bit and leaves the rest [2, p. 14]. The command station sends it as `<b CAB CV BIT VALUE>` [18]. None of the four manuals says its decoder accepts this instruction on the main. It needs one test per decoder, with a read on the programming track afterwards.

## Not confirmed

- Kato's EM13 instruction sheet. The host did not resolve, and no archived copy exists [11]. Everything on the EM13 rests on the Digitrax manual and on JMRI.
- Which Digitrax series the EM13 is, and its CV7. The roster has 0.
- Whether any of the four decoders accepts a bit write on the main.
- A D&H CV list for firmware 3.13. The manual read is for 3.15.
- The D&H CV5 formula. D&H gives the end points and "near-logarithmic" only.
- Whether full-throttle speed is proportional to CV5 on the Lenz and the ESU.
- What CV5 = 0 or 1 does on the Lenz and the ESU.
- Whether CV6 at the midpoint gives a straight line on the Lenz, whose curve is smoothed, and on the ESU.
- Which LokPilot 5 models have the 3-point mode. The manual's text and its CV table disagree. The 8th edition was not read [8].
- The unit of CV3 and CV4 on the LokPilot 5 micro DCC: 0.25 s or 0.896 s.
- The cause of the ESU run-on. The manual gives no stopping time for the motor with CV4 = 0.
- Whether the Digitrax trims CV66 and CV95 act with the table off, and what CV6 = 0 does when CV5 is below 128.
- The meaning of Lenz CV128, and any CV that tells 10311-01 from 10311-02.
- Whether a D&H DH05C Gen. 1 and Gen. 2 differ in any CV used here.

## Sources

1. NMRA, S-9.2.2 Configuration Variables for Digital Command Control, July 2012. Table 1 p. 2; CV2, CV5, CV6 p. 3; CV19 p. 4; CV29 p. 6; CV65–95 p. 7. https://www.nmra.org/sites/default/files/standards/sandrp/DCC/S/s-9.2.2_decoder_cvs_2012.07.pdf
2. NMRA, S-9.2.1 DCC Extended Packet Formats, 24 January 2025. Consist control p. 5; §2.3.2.1 p. 6; speed and direction p. 7; §2.3.7 pp. 12–14. https://www.nmra.org/sites/default/files/standards/sandrp/DCC/S/s-9.2.1_dcc_extended_packet_formats.pdf
3. Döhler & Haass, Locomotive decoder and vehicle function decoder manual (EN), "from firmware version 3.15", PDF dated 20 January 2026. §12.1 p. 63; CV list pp. 65–80; §12.3 p. 81; Supplement 1 p. 102; Supplement 2 p. 104; Supplement 5 p. 111; Supplement 6 p. 112; Supplement 8 p. 114. https://doehler-haass.de/cms/media/pdf/DH05C_DH10C_DH16A_en.pdf
4. Döhler & Haass, Häufige Fragen (FAQ), read 2026-12-10. "Wie hängen Fahrstufe, Höchstgeschwindigkeit und Kennlinie zusammen?"; "Wie kann ich die Lastregelung ausschalten?"; "Wie sieht das standardmäßige Function Mapping aus?"; footnotes to the decoder table. https://doehler-haass.de/cms/pages/haeufige-fragen.php
5. Lenz, Information SILVERmini+, art. no. 10310-02 and 10311-02, 5th ed. 10/19. English text pp. 25–40; CV table pp. 34–40. https://www.lenz-elektronik.de/media/96/4f/39/1734005095/b_10310-02.pdf
6. Lenz, Handbuch Lokdecoder+ 90008, 4. Auflage 10/17. §7 pp. 24–26; §8 pp. 27–30; §10 pp. 32–33; §11 pp. 34–35; §12 p. 36; §13 pp. 37–39; §14 p. 40; §19 p. 58; §21 pp. 61–62; §23 p. 68; §24.1–24.2 pp. 69–71. https://www.lenz-elektronik.de/media/f4/c5/da/1733844005/b_90008_d.pdf
7. ESU, LokPilot 5 instruction manual, 7th ed., May 2021, P/N 51211, from decoder firmware 5.3.128, hosted by Intermountain Railway. §7.1–7.2 pp. 36–37; §8.2.1 p. 40; §10.1–10.10 pp. 46–52; §11 pp. 52–55; §12.2 pp. 56–64; CV table pp. 76–83. https://intermountain-railway.com/distrib/esu/LokPilot-5-ESU-English-Manual-Edition7.pdf
8. ESU, Instruction manuals for digital decoders, listing "Instruction manual for LokPilot 5 Family", 8. Auflage, 24.01.23 (listing read; manual not read). https://www.esu.eu/en/downloads/instruction-manuals/digital-decoders/
9. Digitrax, Mobile & Sound Decoder Manual, Second Edition (Series 3, 4, 5 and 6), updated 11/17. §5.2–5.3 pp. 28–29; CV table pp. 31–35; §7.2 pp. 36–38; §8.1 p. 40; §8.2 pp. 41–43; §8.3 pp. 43–46; §8.4 pp. 46–47; §8.5 pp. 47–49; §8.6–8.7 pp. 50–51; §10.1 p. 66. https://www.digitrax.com/static/apps/cms/media/documents/documentation/Decoder_Manual_V2-01_2014.pdf
10. Digitrax, Mobile Decoder Manual, updated 8/10. §6.6–6.7 pp. 37–38. https://www.digitrax.com/static/apps/cms/media/documents/documentation/decodermanual.pdf
11. Kato, 29-351 EM13 instruction sheet (EN). Not reachable on 2026-12-10. https://dev3.katousa.com/PDF/29-351-EM13-English.pdf
12. JMRI repository, commit 46989be87f18f02728fb9eaf4f35d686bce80578, 2026-12-09, directory `xml/decoders/`. https://github.com/JMRI/JMRI/tree/master/xml/decoders
13. JMRI, `Doehler_Haass_train_fw3.13_DH05-22B_PD05-21A.xml` and `doehler_haass/Vars_common.xml`, `Vars_post2012_base.xml`, `cv124_fw3.06.xml`, `cv260-265_fw3.06.xml`, `cv63_fw3.15.xml`, `cv60_bits1-3_fw3.15.xml`. https://github.com/JMRI/JMRI/blob/master/xml/decoders/Doehler_Haass_train_fw3.13_DH05-22B_PD05-21A.xml
14. JMRI, `Lenz_Plus_2010.xml` and `lenz/vStartHighMid.xml`. https://github.com/JMRI/JMRI/blob/master/xml/decoders/Lenz_Plus_2010.xml
15. JMRI, `ESU_LokPilot5.xml`, `ESU_LokPilotV4.0.xml`, `ESU_LokSound5.xml`, `ESU_LokSoundV4_0.xml`, `esu/v5standardCVs.xml` and `esu/v4decoderInfoCVs.xml`. https://github.com/JMRI/JMRI/blob/master/xml/decoders/ESU_LokPilot5.xml
16. JMRI, `Digitrax_Kato_EM13.xml`, `Kato_em13.xml` and `digitrax/cv54.xml`, `bemf.xml`, `cv61Series6.xml`, `mfgVersionId.xml`. https://github.com/JMRI/JMRI/blob/master/xml/decoders/Digitrax_Kato_EM13.xml
17. JMRI, `LICENSE.txt`. https://github.com/JMRI/JMRI/blob/master/LICENSE.txt
18. DCC-EX source, DCCEXParser.cpp (`case 'w'`, `case 'b'`) and DCC.cpp (`writeCVBitMain`). https://github.com/DCC-EX/CommandStation-EX
19. JMRI DecoderPro roster entries for the four decoders, as JMRI last read or wrote them. Local files, not published.
