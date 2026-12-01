(MOW panel - outline - 1/32in flat end mill, 0.79 mm)
(through depth 1.8 mm in 3 passes, feed 180 mm/min)
(run LAST, after traces and holes)
(G54 origin = lower-left corner of the board, Z0 = copper surface)
G21
G90
G54
G00 Z5.000
M03
G00 X-0.395 Y-0.395
G00 Z0.500
G01 Z-0.600 F60
G01 X-0.395 Y55.015 F180
G01 X69.295 Y55.015
G01 X69.295 Y-0.395
G01 X-0.395 Y-0.395
G01 Z-1.200 F60
G01 X-0.395 Y55.015 F180
G01 X69.295 Y55.015
G01 X69.295 Y-0.395
G01 X-0.395 Y-0.395
G01 Z-1.800 F60
G01 X-0.395 Y55.015 F180
G01 X69.295 Y55.015
G01 X69.295 Y-0.395
G01 X-0.395 Y-0.395
G00 Z2.000
G00 Z5.000
M05
M30
