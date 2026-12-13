# Locomotive momentum: what decoders, software and operators do

Research for a central momentum rule that feels sluggish. Under that rule speed is linear in scale km/h, at 10 km/h/s up and 15 km/h/s down, sent every 0.1 s, with decoder CV3/CV4 = 0. Scale is mostly N (1:160). Sources are numbered at the end. "Forum" marks evidence that is only from a forum or a personal page.

## Summary

How momentum is set:

- Every decoder sets momentum as a time from standstill to full throttle, not as a rate in km/h/s. The NMRA unit is 0.896 s per CV3 unit [1]. ZIMO uses 0.9 s [4]. ESU LokSound 5 and LokPilot 5 use 0.25 s, and the North American "LokSound 5 DCC" uses 0.896 s [3]. Uhlenbrock uses about 1 s [10] and Digitrax about 2.8 s at 28 steps [7].
- So a decoder's rate in km/h/s grows with the locomotive's top speed. A fast N locomotive with a small CV3 gains tens of scale km/h per second.

Why the central rule feels slow:

- 10 km/h/s matches NMRA CV3 ≈ 28 on a locomotive that does 250 km/h at full throttle, or ESU CV3 ≈ 100. On a 120 km/h locomotive it matches NMRA CV3 ≈ 13, or ESU ≈ 48.
- Maker defaults and common starting values reach speed much sooner. These are: ESU CV3 = 28, which is 7 s to full [3]; ZIMO CV3 = 2, which is 1.8 s [4]; Uhlenbrock 5, which is about 5 s [10]; D&H 3 [11]; and the forum starting point CV3 = 10, which is 9 s [30].
- For a 250 km/h locomotive these pick up 2.5 to 14 times faster than 10 km/h/s. This is the most likely cause of the "sluggish" report. It stays unconfirmed until the CV3/CV4 values the locomotives had are read back.

Prototype figures:

- 10 km/h/s is 2.8 m/s². That is already 2.3 times the starting acceleration of a modern EMU, 1.2 m/s² [32], and twice a passenger train's nominal emergency deceleration [33].
- Prototype rates are therefore no guide. Operators report that prototype acceleration on a compressed layout never reaches line speed [37, forum].

Options, and what is known about each:

1. Express the rate as a fraction of each locomotive's top speed, as CV3 does (time 0 to full). This matches what the owner felt before. It is what JMRI Dispatcher's default ramp does: 0 to 100% throttle in 10 s, in 1% steps every 100 ms [16][17].
2. Keep the rate fixed in km/h/s but raise it, to 25–40 km/h/s up. This is the same order as ESU defaults on a 250–300 km/h locomotive. It is simple, but a slow switcher and a fast express then pick up alike.
3. Make the rate depend on speed. One form is constant acceleration up to a crossover speed, then falling as 1/v (tractive effort limit, then power limit). JMRI's RAMP_PHYSICS does this [22], and it matches prototype physics [34]. Another form is TCS's three-zone rates [12]. Both give a quick start and a slower approach to top speed. ZIMO CV121/CV122 do the opposite: they stretch the low-speed part to suggest a heavy train [4].
4. Start the ramp at the locomotive's lowest reliable speed, not at 0.5 km/h. Decoders do this with Vstart, CV2 [1]. JMRI's physics ramp starts at the minimum reliable operating speed [22]. Without it, the first steps may be too small for the motor to move the locomotive, which shows as a delay. Forum posts describe exactly this delay with high CV3 and low CV2 [30].
5. Keep stop braking separate from slowing down. Makers give a gentle rate for throttle-down and a firmer brake key or a fixed braking distance [3][4][5][8][10]. Default deceleration is about 1.25 to 2 times as fast as acceleration (ESU 28/21, ZIMO 2/1), but some makers set it the other way for coasting (TCS mainline 20/60) [3][4][14]. The central 1.5 ratio sits inside that range.
6. Leave a small decoder CV3/CV4 (NMRA 1–2, ESU 4–7, about 1–2 s to full) to blend 128-step jumps between central commands. This is an inference, not something a source recommends. It adds 7–14 ms per speed step of lag.

What does not help, or is a risk:

- Prototype-literal rates [37, forum].
- ZIMO-style low-speed stretching, if the problem is slow pick-up [4].
- Very frequent commands. JMRI's distance and physics planners send no more than 2 per second, because "sending more frequently than ~2/sec can become inaccurate due to delays through the chain" [22]. JMRI Dispatcher's plain ramp still uses 100 ms by default [17], so practice is mixed.

## Conversion: CV values that match the central rule

Decoder rate = top speed / (CV × unit). Time is not scaled, so scale km/h/s compares directly with prototype km/h/s.

| Decoder unit (0 to full per CV unit) | CV3 for 10 km/h/s, 250 km/h loco | CV3 for 10 km/h/s, 120 km/h loco | CV4 for 15 km/h/s, 250 km/h | CV4 for 15 km/h/s, 120 km/h |
|---|---|---|---|---|
| NMRA 0.896 s (SoundTraxx, ESU LokSound 5 DCC, TCS CV23/24) [1][3][5] | 28 | 13 | 19 | 9 |
| ZIMO 0.9 s [4] | 28 | 13 | 19 | 9 |
| ESU LokSound 5 / LokPilot 5, 0.25 s [3] | 100 | 48 | 67 | 32 |
| Uhlenbrock about 1 s (internal max 200) [10] | 25 | 12 | 17 | 8 |
| Döhler & Haass "seconds" (unit not resolved) [11] | 25 | 12 | 17 | 8 |
| Digitrax about 2.8 s (0.1 s per step, 28 steps) [7] | 9 | 4 | 6 | 3 |
| DCC-EX `<m>` in ms per 128-step speed code [23][24] | 198 ms | 95 ms | 132 ms | 63 ms |

What maker defaults give, in km/h/s, for a 250 and a 120 km/h locomotive. Sound projects replace these defaults [3][4].

| Default | 0 to full | Up, 250 / 120 | Down, 250 / 120 |
|---|---|---|---|
| ESU LokSound 5 CV3 = 28, CV4 = 21 [3] | 7 s up, 5.25 s down | 36 / 17 | 48 / 23 |
| ZIMO CV3 = 2, CV4 = 1 [4] | 1.8 s, 0.9 s | 139 / 67 | 278 / 133 |
| Uhlenbrock CV3 = CV4 = 5 [10] | about 5 s | 50 / 24 | 50 / 24 |
| D&H CV3 = CV4 = 3 [11] | 3 s if the unit is seconds | 83 / 40 | 83 / 40 |
| Digitrax, SoundTraxx, TCS CV3 = CV4 = 0 [5][7][12] | instant | — | — |
| Central rule | 25 s (250), 12 s (120) | 10 / 10 | 15 / 15 |

Distances on an N layout, from v²/2a:

- Central rule: 0 to 80 km/h takes 8 s and 89 scale m, which is 0.56 m of model track. Braking from 80 km/h at 15 km/h/s takes 5.3 s and 0.37 m.
- ESU default on a 300 km/h locomotive (43 km/h/s): 0 to 80 km/h takes 1.9 s and 0.13 m.

## 1. NMRA baseline: S-9.2.2

S-9.2.2, Configuration Variables for DCC, July 2012, is the current standard on the NMRA index. A revision is marked "Draft Revision" with no PDF published [1][2].

- CV2 Vstart, Recommended [1, p. 2 table]. It is "the voltage drive level used as the start voltage on the motor". It "shall correspond linearly to the voltage applied to the motor at speed step one" [1, p. 3].
- CV3 Acceleration Rate, Recommended [1, p. 2]: "The formula for the acceleration rate shall be equal to (the contents of CV#3*.896)/(number of speed steps in use). For example, if the contents of CV#3 =2, then the acceleration is 0.064 sec/step for a decoder currently using 28 speed steps." A value of 0 means "no programmed momentum during acceleration" [1, p. 3].
- CV4 Deceleration Rate: "in the same fashion as acceleration above" [1, p. 3].
- Time from 0 to full = (CV3 × 0.896 / N) × N = CV3 × 0.896 s, whatever the step mode N (14, 28 or 128). Only the time per step changes with N. This is arithmetic from the formula. The standard says nothing about the shape of speed against time beyond equal time per step.
- CV23 and CV24 (Acceleration and Deceleration Adjustment) are Optional [1, p. 2]. They use the same 0.896/N formula on a 7-bit value, with bit 7 the sign (0 add, 1 subtract). Overflow gives the maximum rate and underflow gives no momentum. "The expected use is for changing momentum to simulate differing train lengths/loads, most often when operating in a consist" [1, p. 5].
- A fixed time per step makes the ramp linear in speed step. TCS's wiki and SoundTraxx quote the same formula [5][13]. Mark Gurries notes that brands deviate: ESU uses 0.25 instead of 0.896, and TCS splits the range into three zones [15, personal site].

## 2. Decoder makers

### ESU (LokSound 5 manual, 8th ed., firmware 5.0.60 [3])

- CV3: "This value multiplied by 0.25 is the time from stop to maximum speed. For LokSound 5 DCC: The unit is 0.896 seconds". Default 28. CV4 is the same from maximum speed to stop, default 21 [3, CV table p. 96]. In the European decoder this is 7 s up and 5.25 s down.
- Example: "value 60 in CV 4 results in a regular braking time of 15 seconds" [3, §10.6 p. 60].
- Up and down are independent [3, §10.1 p. 55].
- Shape: "The times set in these CVs work speed dependant. Therefore, the acceleration distance and the brake distance are longer at high speeds" [3, §10.1]. The ramp is a fixed time from 0 to full on 256 internal steps [3, §10.2 p. 56]. The manual does not say whether it is linear in the internal step.
- A function can switch momentum off [3, function table p. 75]. Shunting mode halves speed, trimmed by CV101 [3, §10.1.1–10.1.2 p. 55].
- Constant braking distance [3, §10.5 pp. 59–60]:
  - CV254 sets the distance. 0 means time mode.
  - With CV253 = 0 the loco "starts immediately to stop linearly", so it stops at the CV254 distance from any starting speed.
  - With CV253 > 0 the loco drives on, then brakes at a constant rate set by CV253.
  - CV255 sets a separate reverse distance.
  - The feature is active only in brake sections, unless CV27 bit 7 applies it whenever speed step 0 is commanded.
- Brake functions [3, §10.6 p. 60]:
  - CV179–181 each reduce the CV4 time by a fraction while held, and they add up.
  - CV182–184 cap speed while a brake key is held.
- Load [3, §10.7 p. 61]: "Acceleration time = CV 3 * (load value / 128)", and the same for CV4. CV103 and CV104 choose the load.
- Drive Hold: "keeps the speed constant. Throttle changes do only influence the sound" [3, p. 74].
- Not confirmed: the "Run 8" and "Coasting" features named in some ESU marketing. The search found no such text in the LokSound 5 or LokPilot 5 manuals.

### ZIMO (MX decoder manual, large-scale edition, same CV set [4])

- CV3: "The value multiplied by 0.9 equals acceleration time in seconds from stop to full speed". Default 2. CV4 default 1. Sound projects set their own [4, §5.7 p. 25].
- Shape: CV3 and CV4 follow "the relevant NMRA standard, which demands a linear progression (the time between speed step changes remains constant over the whole speed range)". The rates "refer to the 255 internal steps which are spaced equally from 0 to full speed. The selected speed table ... does not influence the momentum behavior". "The momentum CANNOT be changed by bending the speed curve in the speed tables" [4, §5.7 pp. 25–26].
- CV121 and CV122 (exponential acceleration and deceleration), 0–99, default 0. They stretch the ramp "in the lower speed range":
  - The tens digit sets the share of the speed range, 0–90%.
  - The ones digit sets the curve, 0–9.
  - Suggested test values are 11, 23 and 25 [4, p. 25].
- CV123 (adaptive): "Raising or lowering the speed to the next internal step occurs only if the preceding step is nearly reached". 11 is strongest and "sometimes makes the start impossible" [4, p. 25].
- CV23 and CV24 trim CV3 and CV4 for load or consist. CV111 sets an emergency-stop time [4, p. 25].
- CV146 (gear backlash): after a direction change the motor turns at CV2 minimum for a set time before it accelerates. A value of about 100 gives about 1 s [4, p. 26].
- CV309 and CV349 (brake key): with a brake key, ZIMO suggests CV4 = 50–250 and CV349 = 5–20. Throttle to 0 then "simulates coasting", and the key stops the train [4, p. 26].
- CV140–CV143 (distance-controlled stopping), triggered by HLU or ABC [4, §5.12 pp. 29–30]:
  - CV141 sets the distance. 255 is "about 500m ... for a real train or 6m (18 ft) in HO".
  - It applies only to stops. Speed reductions still use CV4.
  - "The deceleration rate within distance-controlled stopping is always applied exponentially, that is the deceleration rate is high in the top speed range followed by gentle braking until the train comes to a full stop".
- Shunting keys can reduce or remove CV3, CV4 and CV121–123 [4, §5.13 p. 30].
- A personal article from the 2mm Association, not a maker note:
  - Exponential acceleration "can give an impression of greater mass in a train when changing between stopped and moving".
  - The author uses 11, 12 or 21.
  - It says of all this: "these are all very personal things" [31].

### SoundTraxx (Tsunami2 Diesel Technical Reference [5])

- CV3: "Seconds/Speed Step = CV 3 × 0.896 ÷ Number of Speed Steps". At 0 the locomotive responds instantly, and at 255 it takes "approximately 3.8 minutes". Default 0. CV4 works the same way, default 0 [5, pp. 8–9].
- In 14- and 28-step mode a nonzero CV3 or CV4 makes the decoder "interpolate between speed steps" to avoid lurching [5, pp. 8–9].
- CV23 and CV24 are signed offsets, used when the consist address is active [5, around p. 20].
- Brakes [5, pp. 69–70]:
  - CV116, dynamic brake: the rate is CV4 + CV116, down to speed step 8 only.
  - CV117, independent brake: (CV4 + CV117) × 0.896 / N.
  - CV118, train brake: the same form.
- Dynamic Digital Exhaust follows motor load for sound only. Nothing found ties it to acceleration.
- Econami lists CV3, CV4 and CV117 "F11 Brake Rate", which is added to CV4 [6]. The Econami formula and defaults were not confirmed.

### Lenz (Lokdecoder+ handbook 90008 [8]; SILVERmini+ sheet [9])

- CV3 and CV4 run 0–255 with no unit or formula given. Up and down are independent [8, §10 p. 32].
- "Diese Verzögerungen arbeiten geschwindigkeitsabhängig". The figure shows braking distance growing with speed [8, §10 p. 32].
- Defaults on the SILVERmini+ are CV3 = 6 and CV4 = 5 [9].
- CV59 picks the function that turns momentum off, F4 by default [8, §10.1].
- Rangiergang (shunting) halves speed, F3 by default [8, §14 p. 40].
- Konstanter Bremsweg (constant braking distance), CV51/CV52 [8, §13 pp. 37–39]:
  - The distance does not depend on speed.
  - It acts only on a change to step 0. A drop from 28 to 10 uses CV4.

### Döhler & Haass (DH05C/DH10C/DH16A manual [11])

- CV3: "The value corresponds to the time in seconds from start to maximum speed". Default 3. CV4 is the same, default 3 [11, CV table pp. 65–72]. A supplement implies a finer internal unit, and the unit was not resolved.
- CV62 sets the shunting-mode delay. CV63 is a start delay in 100 ms units, switchable by a function [11].
- Constant braking distance, CV154 and CV155: find the CV4 that stops correctly from full speed, then write CV4 × 8. "The decoder now automatically calculates the necessary 'braking ramp' for all other speed steps" [11, p. 72 and Supplement 5].

### TCS (Comprehensive Programming Guide [12]; wiki [13][14])

- CV3 and CV4 default to 0. "Typical values ... between 5-50" [12, p. 20].
- Variable momentum, three zones for each direction [12, p. 21; 13]:
  - Acceleration: CV3, then CV129/130, then CV131/132.
  - Deceleration: CV4, then CV125–128.
  - Typical change points are 80–150 and typical rates 10–90.
  - The wiki says deceleration can use a different rate at low speed so the train creeps to a stop.
- Brake key: CV126 sets the braking rate, and while it is applied "only the braking deceleration will be considered" [12, pp. 13–14].
- WOWSound momentum function [14]:
  - Switching: acceleration 5, deceleration 5.
  - Mainline: acceleration 20, deceleration 60, so the train slows three times more slowly than it speeds up.
  - The unit of these indexed CVs was not confirmed.

### Digitrax (Decoder Manual [7])

- CV03 and CV04 take 0–31: "the rate of speed step change is approximately 1/10 second per increment". A value of 01 gives "about 2.8 seconds ... stopped to full speed" on 28 steps. 00 gives an "immediate response" [7, §6.4–6.5 pp. 36–37].
- The manual advises to "keep the programmed CV values small" [7].
- Yard mode in Series 3 decoders halves top speed and momentum [29, forum].

### Uhlenbrock (CV table Bes74xxx [10])

- CV3: "1 bedeutet, alle 5 ms wird die aktuelle interne Geschwindigkeit um 1 erhöht. Beträgt die interne maximale Geschwindigkeit z.B. 200 ..., dann beträgt die Anfahrzeit von 0 auf Fmax 1 Sekunde". Default 5. CV4 uses the same factor, default 5 [10, p. 2].
- The ramp is linear in internal speed.
- CV144–147 hold alternative delay sets that a function selects [10, p. 5].
- CV138–143 give a constant braking distance in cm, with the locomotive's top speed in cm/s in CV141 [10, p. 5].

### Not found

Kühn, Tran and Lais manuals were not found. A Massoth figure exists only as a search snippet, and two versions of it disagree.

## 3. Momentum in command stations and software

### JMRI Dispatcher, Auto Active Trains [16][17][18]

- Ramp choices are NONE, FAST, MEDIUM, MED_SLOW, SLOW, SPEEDPROFILE and PHYSICS. The source comment says "The ramp rates below are in addition to what the decoder itself does" [16, lines 78–86].
- Defaults: `_MinThrottleInterval = 100` ms "between consecutive throttle commands", and `_FullRampTime = 10000` ms "for RAMP_FAST to go from 0% to 100%" [17, lines 563–564].
- Step size: `speedIncrement = (100 / (fullRampTime / minThrottleInterval) / rampRate) / 100` [16, lines 2995–3001]. FAST is 1% of throttle every 100 ms. MEDIUM, MED_SLOW and SLOW are 2, 3 and 4 times slower.
- The ramp is linear in throttle fraction, which is a fraction of top speed per second, like CV3.
- Help text [18]:
  - RAMP_FAST "is probably appropriate for most decoders".
  - RAMP_SLOW is "Too slow for almost all decoders".
  - "If the decoder is doing the desired job, select RAMP_NONE".
- The FAST default (0 to full in 10 s) is about NMRA CV3 = 11.

### JMRI RAMP_PHYSICS [22]

- Added to RosterSpeedProfile in 2026 (file at commit 14f5997d0b, 2026-11-15). It uses roster mass, power and tractive effort.
- Each 50 ms slice computes `F_power = P_avail / v`, `F_drive = min(TE_avail, F_power)` and `a = (F_drive − F_rr) / mass`, in full-scale units [22, lines 2044–2049].
- So acceleration is constant at low speed and falls as 1/v above the speed where power limits it.
- The plan starts at the minimum reliable operating speed: `if (v0_fs < vMin_fs) v0_fs = vMin_fs` [22, lines 1977–1980].
- Commands go out no more than every 500 ms: "The maintainers have found that sending more frequently than ~2/sec can become inaccurate due to delays through the chain and other concurrent traffic" [22, lines 1005–1009].

### JMRI Warrants [19][20][21]

- Defaults are a ramp step time of 1000 ms and a throttle increment of 0.0238, about 3 of 126 steps [19].
- Ramps are "stepwise" in throttle setting. The increment is the "initial throttle increment when increasing speed, or last increment when decreasing speed" [20].
- SpeedUtil reads the decoder's CV3 and CV4 and models them with the NMRA formula. It also keeps a minimum change time: "Even with CV == 0, there must be some time to change speed" [21].
- So warrants expect decoder momentum and account for it. They do not require it to be zero.

### DCC-EX [23][24]

The command station has its own momentum, off by default.

- Setting it [24]:
  - `<m cab accel [decel]>` is in ms per speed step, for example "`<m 3 21 42>` sets loco 3 to 21 mS/step accelerating and 42 mS/step when decelerating".
  - "Setting Momentum 7,14,21 etc is similar in effect to setting a decoder CV03/CV04 to 1,2,3".
  - `<m LINEAR>` and `<m POWER>` choose the shape.
- How it runs [23]:
  - Values are stored in 7 ms units (`MOMENTUM_FACTOR=7`).
  - The reminder loop moves the speed code toward the target by one 128-step code per period.
  - Default is POWER (`linearAcceleration=false`). There, acceleration momentum is reduced by `(target−current)/8`, so a large throttle change accelerates faster at first.
  - Deceleration is always linear.
- This keeps the ramp next to the track output, with no host-to-station latency per step.

### Rocrail [25][26]

- "Regulated" is the default and is described as for decoders with momentum. Unchecking it is "only if the decoder has accelerating and decelerating not implemented" [25].
- The central "Interval" is marked Deprecated: "With modern decoders this parameter is not needed and should be left to zero". One unit is 100 ms. Larger steps "reduce the amount of necessary steps respectively speed commands" and "help to avoid the above mentionned overload of the command station" [25].
- "Adjust acceleration" writes a new CV3 by programming on the main, based on train weight [25].
- Block Brake Timer (BBT): "Rocrail sends decreasing speed commands to the locomotive at regular times" between ENTER and IN, with a default start interval of 100 ms. It learns the interval from where the train arrives [26].

### iTrain

- The manual could not be reached; the vendor site has no online manual.
- One user writes "The first thing I do is set CV3 and CV4 to 0" and that iTrain's simulated inertia, with "step delay and step size", replaces them. He says the iTrain documentation recommends this [27, forum].

### TrainController (Freiwald)

- No vendor document could be read.
- A forum post says it profiles each locomotive, turns decoder momentum off and sends each braking step from the computer [28, forum].

### Central versus decoder momentum

- Quantisation: 126 speed steps. On a 250 km/h locomotive one step is about 2 km/h, so at 10 km/h/s the speed sent changes every 0.2 s. With CV3 = 0 the decoder jumps at each step. SoundTraxx notes that a nonzero CV3 interpolates between steps [5]. Whether the jumps are visible in N was not confirmed.
- Latency and command rate:
  - JMRI keeps 100 ms for its plain ramp [17], but 500 ms for its newer planners because faster sending "can become inaccurate" [22].
  - Rocrail deprecated central stepping because of command-station load [25].
  - DCC-EX avoids host latency by ramping in the command station [23].
- No forum thread was found that measured jerkiness or latency.

## 4. Operators and the prototype

### Values operators use (all forum except TCS)

- Starting points [30, forum]:
  - Set CV2 so the locomotive moves at step 1, then "try 10 in CV3. That's a good starting point".
  - "CV3 set at 10 and CV4 set at 5".
  - "CV4 on my steamers up in the 60-120 range", with a brake key for real stops.
- TCS: "Typical values ... between 5-50" [12]. WOWSound defaults are switching 5/5 and mainline 20/60 [14].
- Switching against mainline [29, forum]:
  - Switchers get less momentum.
  - "switching with a lot of momentum programmed in can be tough" [30].
  - On the prototype, a yard job means "Lot's of fast acceleration, and lots of braking action when stopping".
- "In HO, I hated momentum, the train would seem to react too slowly on my small layouts, even o[n] the mainline" [29, forum].
- No source gave separate N and HO values. None split passenger from freight beyond "a passenger loco on a short train will take off quickly" [30, forum].

### Prototype figures

- Stadler FLIRT 160 EMU: "Starting acceleration 1.2 m/s²", which is 4.3 km/h/s [32, p. 2].
- ETCS examples from the ERA give nominal emergency braking deceleration [33, pp. 22–23]:
  - High-speed train: about 0.8–1.4 m/s² over 0–300 km/h.
  - Conventional passenger train: about 1.2–1.3 m/s².
- Search summaries only, not read in full:
  - Passenger acceleration 0.3–1.3 m/s², service braking 0.7–1.5 m/s² [35].
  - Comfort braking 0.5–0.6 m/s² [36].
- The central rule's 10 km/h/s is 2.8 m/s² and its 15 km/h/s is 4.2 m/s². Both are above what passenger trains do, even in emergency braking.
- Shape: "Tractive effort reduces with speed, and will reach a point where it equals the train resistance" [34, §8.4.1.1]. Diesel and electric models limit force by MaxForce and MaxPower [34, §8.2.2, §8.3].
  - Force is capped at low speed and equals power divided by speed above that. A real train therefore picks up fastest from a stand and slows its gain near top speed.
  - A forum poster plotted this for 1000–3000 hp and asked for a "more logarithmic" curve than CV3's constant rate [37, forum].

### Scale acceleration on a compressed layout (forum only)

- "With 'prototypical' acceleration, the train would NEVER reach full speed" on a layout with about 10 scale miles [37, forum].
- If you compress prototype curves for model distances or a fast clock, "what you will end up with is essentially a square wave, all the acceleration in the first little bit" [37, forum].
- "You wouldn't want to use a dcc setup that replicated the real acceleration rates" [37, forum, a retired engineer].
- DCC Wiki: "the physics don't scale" [38, search summary].
- No NMRA or Model Railroader article on this was found.

## 5. The sluggish feel

### (a) Ramp linear in speed step against linear in real speed

- Decoders ramp in their own step scale at a constant time per step [1][4][5][10].
  - ZIMO says its 255 internal steps are "spaced equally from 0 to full speed", and the speed table does not change the ramp [4].
  - With load regulation, the internal step stands for motor speed. The decoder ramp is then close to linear in real speed, from Vstart up to full speed.
- For decoders that ramp in throttle steps (the NMRA wording, Digitrax, SoundTraxx), a curved speed table bends the ramp in real speed:
  - Where the table rises fast at low steps, low speed is reached quickly.
  - Where it is exponential, the train lingers at low speed.
- No source measured how far real speed departs from linear on a typical decoder.
- The central rule is linear in measured km/h. For a decoder with a straight table, the shape is therefore not the main difference. The rate is (b), and so is the start (d).

### (b) Fixed km/h/s against a fraction of top speed per second

This is the largest difference found.

- CV3 fixes the time from 0 to full [1][3][4]. So the decoder's km/h/s is top speed divided by that time. JMRI's default Dispatcher ramp works the same way [16][17].
- The central rule's 10 km/h/s matches long settings:
  - On a 250 km/h locomotive it is 25 s to full (NMRA CV3 ≈ 28, ESU ≈ 100).
  - Maker defaults and common practice give 2 to 10 s to full (section 2 tables, [30]).
- In N, many models run fast at full throttle, so the gap grows with top speed. No source was found for typical N top speeds.

### (c) Different rates at low and high speed

- Physics: acceleration is capped at low speed and falls as 1/v at high speed. JMRI RAMP_PHYSICS implements this [22][34].
- TCS variable momentum gives three separately set zones [12][13].
- DCC-EX POWER mode accelerates faster while the gap to the target is large [23].
- ZIMO CV121/CV122 slow the low-speed range for a sense of mass, and ZIMO's distance-controlled stop brakes hard at speed and gently near rest [4].
- These pull in opposite directions at low speed. Physics and DCC-EX pick up quickly. ZIMO's exponential setting picks up slowly on purpose.
- The forum split shows the same disagreement. One side says a heavy train is slow "at first ... Once it reaches a certain minimum speed most trains begin to accelerate faster" [30, forum]. The other asks for faster early pick-up [37, forum].

### (d) Delay before visible movement

- Decoders put the first step at Vstart (CV2) so the locomotive moves at step 1 [1]. Operators set CV2 first, then CV3 [30, forum].
- With high CV3 and low CV2, "the engine sits there still for a few seconds then starts to go". The advice was to raise CV2 [30, forum].
- LokSound sound projects add a "spin up" delay before motion [30, forum]. D&H has an explicit start delay, CV63 [11]. ZIMO's CV146 runs at minimum after a direction change [4].
- The central rule's first command is 0.5 km/h. If the speed curve runs from (0, 0) to its first measured point, throttle stays below the motor's breakaway for the first few tenths of a second, possibly longer. This is an inference to test, not a source finding.
- JMRI's physics ramp avoids it by starting at the minimum reliable operating speed [22].

### (e) Deceleration against acceleration

Maker defaults:

- ESU: CV4 21 against CV3 28, so deceleration is 1.33 times faster [3].
- ZIMO: 1 against 2, so 2 times faster [4].
- Lenz SILVERmini+: 5 against 6 [9].
- Uhlenbrock and D&H: equal [10][11].
- TCS WOWSound mainline: deceleration 3 times slower, for coasting [14].
- ZIMO's coasting set-up uses CV4 = 50–250 for throttle-down and a brake key at 5–20, so the brake is 3–50 times faster than coasting [4].

Operators (forum):

- One reports a DC pack that takes "a little longer to stop than to speed up" [29].
- Another reports factory momentum with "a delay while speeding up but not while slowing down" [29].

Prototype passenger braking (0.5–1.3 m/s²) is close to EMU acceleration (1.2 m/s²) [32][33][36].

Every maker separates "slow down" from "stop": a brake key, a train brake, or a fixed braking distance [3][4][5][8][10][11]. The central 1.5 ratio, and the separate constant-deceleration stop at the block end, follow the same pattern. ESU CV253 = 0 also brakes "linearly" to a fixed distance. ZIMO uses an exponential profile for the same job instead [3][4].

## Not confirmed

- The CV3 and CV4 values, and the brands, of the owner's decoders before the change. Every comparison above assumes common defaults.
- Typical scale top speed of N locomotives at full throttle.
- Whether NMRA-style decoders ramp in throttle steps or in internal motor steps, other than ZIMO and Uhlenbrock, which say internal.
- ESU "Run 8", "Coasting", "Full Throttle" features. No manual text was found.
- Lenz CV3 and CV4 unit. Döhler & Haass CV3 unit (seconds or finer).
- Econami formula and defaults. TCS WOWSound indexed momentum units.
- Kühn, Tran and Lais manuals. Massoth (a snippet only, which contradicts itself).
- iTrain and TrainController: their own manuals were not reachable. Only forum statements were found.
- Freight acceleration and service braking from a primary railway source. Only search summaries were found.
- Any measurement of jerkiness from 0.1 s central steps with CV3 = 0.
- Separate N and HO, or passenger and freight, CV recommendations from a maker or the NMRA.

## Sources

1. NMRA, S-9.2.2 Configuration Variables for Digital Command Control, July 2012. Table 1 p. 2; CV2–CV4 p. 3; CV23–CV24 p. 5. https://www.nmra.org/sites/default/files/standards/sandrp/DCC/S/s-9.2.2_decoder_cvs_2012.07.pdf
2. NMRA, Index of Standards and Recommended Practices. https://www.nmra.org/index-nmra-standards-and-recommended-practices
3. ESU, LokSound 5 User Manual, 8th ed. (June 2019, P/N 51989), hosted by Bowser. §10.1–10.7 pp. 55–61; p. 74; CV table p. 96. https://www.Bowser-trains.com/docs/51989_LokSound.pdf
4. ZIMO, MX large-scale decoders manual (EN). §5.7 pp. 25–26; §5.12 pp. 29–30; §5.13 p. 30. https://www.zimo.at/web2010/documents/MX-large-scale_decoders_EN.pdf
5. SoundTraxx, Tsunami2 Diesel Technical Reference. pp. 8–9, around 20, 69–70. https://soundtraxx.com/content/Reference/Manuals/Tsunami2/tsu2_diesel_technical_ref.pdf
6. SoundTraxx, Econami Steam User's Guide, Rev. G. https://soundtraxx.com/content/Reference/Manuals/Econami/Econami_Steam_Users_Guide.pdf
7. Digitrax, Decoder Manual V2-01. §6.4–6.5 pp. 36–37. https://www.digitrax.com/static/apps/cms/media/documents/documentation/decodermanual.pdf
8. Lenz, Lokdecoder+ Handbuch 90008, 4th ed. 10/17. §10 p. 32; §13 pp. 37–39; §14 p. 40. https://www.lenz-elektronik.de/media/f4/c5/da/1733844005/b_90008_d.pdf
9. Lenz, SILVERmini+ information sheet 10310-02. https://www.lenz-elektronik.de/media/96/4f/39/1734005095/b_10310-02.pdf
10. Uhlenbrock, CV-Tabelle Bes74xxx. pp. 2, 4–5. https://www.uhlenbrock.de/de_DE/service/download/handbook/de/Bes74xxx_CV_Tabelle.pdf
11. Döhler & Haass, DH05C/DH10C/DH16A manual (EN). CV table pp. 65–72; Supplement 5 p. 111. https://doehler-haass.de/cms/media/pdf/DH05C_DH10C_DH16A_en.pdf
12. TCS, Comprehensive Programming Guide. pp. 13–14, 20–21. https://shop.bachmanntrains.com/documents/TCSComprehensiveProgrammingGuide.pdf
13. TCS wiki, Variable Momentum. https://docs.tcsdcc.com/wiki/Momentum
14. TCS wiki, WOWSound Momentum Function. https://docs.tcsdcc.com/wiki/WOWSound_Momentum_Function
15. Mark Gurries, Momentum Compatibility (personal site, 2016). https://sites.google.com/site/markgurries/dcc-welcome-page/advanced-topics/momentum-compatibility
16. JMRI source, AutoActiveTrain.java. Lines 78–86, 2995–3001. https://github.com/JMRI/JMRI/blob/master/java/src/jmri/jmrit/dispatcher/AutoActiveTrain.java
17. JMRI source, DispatcherFrame.java. Lines 563–564. https://github.com/JMRI/JMRI/blob/master/java/src/jmri/jmrit/dispatcher/DispatcherFrame.java
18. JMRI help, Dispatcher. https://www.jmri.org/help/en/package/jmri/jmrit/dispatcher/Dispatcher.shtml
19. JMRI source, WarrantPreferences. https://jmri.org/JavaDoc/doc/src-html/jmri/jmrit/logix/WarrantPreferences.html
20. JMRI help, Warrant speed changes. https://jmri.org/help/en/package/jmri/jmrit/logix/SpeedChanges.shtml
21. JMRI source, SpeedUtil.java. https://github.com/JMRI/JMRI/blob/master/java/src/jmri/jmrit/logix/SpeedUtil.java
22. JMRI source, RosterSpeedProfile.java (commit 14f5997d0b, 2026-11-15). Lines 1005–1009, 1977–1980, 2044–2049. https://github.com/JMRI/JMRI/blob/master/java/src/jmri/jmrit/roster/RosterSpeedProfile.java
23. DCC-EX source, DCC.h (MOMENTUM_FACTOR) and DCC.cpp (getMomentum, reminder loop, setMomentum). https://github.com/DCC-EX/CommandStation-EX
24. DCC-EX, Consolidated command summary, `<m>`. https://dcc-ex.com/reference/software/command-summary-consolidated.html
25. Rocrail wiki, Locomotive: Interface (Regulated, Interval, Adjust acceleration). https://www.rocrail-wiki.net/doku.php?id=loc-int-en
26. Rocrail wiki, Locomotive: BBT Block-Brake-Timer. https://www.rocrail-wiki.net/doku.php?id=loc-bbt-en
27. JNS Forum, "Block detection and automation test/practice layout", p. 10, 2022 (forum). https://jnsforum.com/community/topic/17953-block-detection-and-automation-testpractice-layout/page/10
28. RMweb, "How does a DCC decoder calculate acceleration/deceleration" (forum). https://www.rmweb.co.uk/forums/topic/182218-how-does-a-dcc-decoder-calculate-accelerationdeceleration/
29. Trains.com forum, "Too momentum or not too momentum", 2006 (forum). Posts 8, 9, 11, 13, 14. https://forum.trains.com/t/too-momentum-or-not-too-momentum/128761
30. Trains.com forum, "CVs for best acceleration rate", 2009 (forum). Posts 1–3, 6, 14, 17, 18. https://forum.trains.com/t/cvs-for-best-acceleration-rate/194088
31. 2mm Scale Association, ZIMO decoders article (personal article). https://www.2mm.org.uk/articles/Zimo-decoders.htm
32. Stadler, FLIRT 160 data sheet (EN). p. 2. https://www.stadlerrail.com/api/docs/x/dda445987e/flirt-160_neutral_en.pdf
33. European Railway Agency, Introduction to ETCS Braking Curves, ERA_ERTMS_040026 v1.5. pp. 22–23. https://www.era.europa.eu/system/files/2022-11/Introduction%20to%20ETCS%20braking%20curves.pdf
34. Open Rails manual 1.3.1, Physics. §8.2.2, §8.3, §8.4.1.1. https://open-rails.readthedocs.io/en/1.3.1/physics.html
35. Springer, Urban Rail Transit paper on train acceleration and braking (search summary only). https://link.springer.com/10.1007/s40864-015-0012-y
36. TU Delft repository, comfort braking 0.5–0.6 m/s² (search summary only). https://repository.tudelft.nl/file/File_3da6241e-4f7d-4c8a-bdf0-d9ff255202eb
37. Trains.com forum, "train acceleration vs horsepower", 2019 (forum). Posts 1, 5, 7, 10, 17. https://forum.trains.com/t/train-acceleration-vs-horsepower/306565
38. DCC Wiki, Loco Momentum (search summary only; the page returned 403). https://dccwiki.com/Loco_Momentum
