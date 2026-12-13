# OBSBOT Meet 2: OBSBOT Meet 2 St, 3840 × 2160 at 20 fps, Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz

Measured on 2026-12-02. Every spread is the 95th percentile less the 5th.

## Setup

| | |
| :--- | :--- |
| Camera | OBSBOT Meet 2: OBSBOT Meet 2 St |
| USB id | 3564:fefb |
| Firmware | not given |
| Mode asked | 3840 × 2160 at 20 fps |
| Mode got | 3840 × 2160 at 19.8 fps |
| CPU | Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz |
| GPU | Intel(R) UHD Graphics 630 (iGPU) |
| Classifier | openvino on GPU, version 0.1.0 |
| Detector | none |

## Camera delay

From the screen flipping to the frame that shows it reaching the service. The screen was MacBook Pro 16-inch (2023) built-in display, and the figure includes the screen's own delay. 60 of 60 flips were seen.

| Flips | Mean | Spread | Longest |
| ---: | ---: | ---: | ---: |
| 60 | 111.6 ms | 129.5 ms | 187.5 ms |

A request's round trip to the service: mean 62.8 ms, longest 166.3 ms, over 10 requests.

## Bench

The processing time per frame, against the sensors scored, on recorded frames.

| Sensors asked | Sensors scored | Frames | Mean | Spread | Longest | From the line |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0 | 300 | 37.6 ms | 0.9 ms | 46.5 ms | -16.7 ms |
| 10 | 10 | 300 | 66.9 ms | 164.6 ms | 492.9 ms | -1.3 ms |
| 100 | 100 | 300 | 214.0 ms | 300.4 ms | 1176.0 ms | 20.1 ms |
| 1000 | 994 | 300 | 1440.0 ms | 122.8 ms | 2121.6 ms | -2.0 ms |

The line: 54.3 ms plus 1.396 ms per sensor. It reaches the camera's frame interval, 50.5 ms at 19.8 fps, at 0 sensors. Past that the service falls behind the camera, and the prediction stops holding.

## Running service

`latest` was read 60 times, one a second. The frame rate and the sensors are the means of those readings. The service delay is over every frame scored in that time. The report delay is over every such frame's service delay added to every camera delay above.

| Figure | Mean | Spread | Samples | Longest |
| :--- | ---: | ---: | ---: | ---: |
| Frame rate | 11.8 fps | | 60 | |
| Sensors | 30 | | 60 | |
| Service delay | 111.4 ms | 64.7 ms | 987 | 182.9 ms |
| Report delay | 223.0 ms | 153.0 ms | 59220 | 370.3 ms |
