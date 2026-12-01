(SRM-20 air-cut test WITH spindle: stays 10 mm ABOVE the work origin)
(Two 20 mm squares at 300 mm/min, about 35 seconds, spindle on like a real job)
G21
G90
G54
G00 Z10.000
M03
G00 X0 Y0
G01 Z10 F300
G01 X20 Y0
G01 X20 Y20
G01 X0 Y20
G01 X0 Y0
G01 X20 Y0
G01 X20 Y20
G01 X0 Y20
G01 X0 Y0
G00 Z10.000
M05
M30
