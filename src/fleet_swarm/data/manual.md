# Synthetic Battery-Electric Bus Maintenance Manual (Model SB-12)

SYNTHETIC DOCUMENT. Written for this project. Limits, codes, parts and procedures are invented and must not be used on a real vehicle.

## 2.3 Transient and single-sample alerts
Fault: NO_FAULT
Part: none
Single-sample spikes on an otherwise steady signal are electrical noise. Log the event and take no action unless the reading persists for three or more consecutive samples.

## 3.2 Traction battery thermal event
Fault: BATTERY_THERMAL_EVENT
Part: none
A cell temperature above 60 C that keeps rising after load is removed indicates a thermal event inside the traction battery pack. Coolant flow is normally unaffected. Stop the vehicle in the open, evacuate passengers and call the fire service. Do not drive to the depot and do not open the pack.

## 3.4 Battery coolant pump failure
Fault: BATTERY_COOLANT_PUMP_FAILED
Part: P-3401
Low battery coolant flow followed by a slow rise in cell temperature indicates a failed coolant pump. The inverter shares this coolant loop, so an inverter temperature warning often follows as a secondary fault. Replace the pump and bleed the loop before clearing codes.

## 3.6 High-voltage isolation loss
Fault: HV_ISOLATION_LOSS
Part: P-3602
Falling isolation resistance between the high-voltage bus and chassis indicates damaged cable insulation or water ingress in a connector. Below 100 ohm per volt the vehicle is an electric shock hazard. Stop, evacuate and isolate at the service disconnect.

## 4.2 Inverter overtemperature
Fault: INVERTER_COOLING_RESTRICTED
Part: P-4205
High inverter temperature with normal battery coolant flow indicates a restricted inverter cold plate or a blocked radiator. The drive derates torque first. Flush the cold plate and check the radiator fan.

## 4.3 Inverter gate driver fault
Fault: INVERTER_GATE_DRIVER
Part: P-4310
A gate driver desaturation code with sudden loss of torque and normal inverter temperature indicates a failed phase module. Replace the phase module as a unit.

## 5.2 Brake air leak
Fault: BRAKE_AIR_LEAK
Part: P-5203
Rapid loss of air pressure in one brake circuit while the air compressor is running indicates a ruptured line or failed relay valve. Stopping distance increases as pressure falls. Stop the vehicle immediately and do not release the spring brakes.

## 5.4 Air compressor failure
Fault: AIR_COMPRESSOR_FAILED
Part: P-5401
Slow loss of air pressure in both brake circuits together with an air compressor drive code indicates the compressor is no longer charging the reservoirs. Pressure is lost with each brake application.

## 5.6 Brake pressure sensor fault
Fault: BRAKE_PRESSURE_SENSOR
Part: P-5602
A pressure sensor signal circuit code with one brake circuit stepping to zero, while the other circuit stays normal, indicates a sensor or wiring fault. Until pressure is confirmed with a gauge, treat the reading as a real loss of brake pressure.

## 6.2 HVAC compressor overcurrent
Fault: HVAC_COMPRESSOR_OVERCURRENT
Part: P-6201
High HVAC compressor current indicates a seizing compressor or a blocked condenser. Disable the HVAC compressor and ventilate. The fault does not affect traction or braking.

## 6.3 Low refrigerant charge
Fault: HVAC_REFRIGERANT_LOW
Part: P-6302
Rising cabin temperature with a low refrigerant pressure code and normal compressor current indicates a refrigerant leak. Leak-test and recharge the system.

## 7.2 DC-DC converter failure
Fault: DCDC_CONVERTER_FAILED
Part: P-7201
Low 24 V bus voltage with a DC-DC converter code indicates the low-voltage battery is no longer being charged. Controllers then drop off the network, so communication timeout codes from several modules are secondary faults. Repair the converter first.

## 7.4 CAN gateway intermittent
Fault: CAN_GATEWAY_INTERMITTENT
Part: P-7403
Communication timeout codes from several modules with a normal 24 V bus voltage indicate an intermittent CAN gateway or a loose backbone connector. Missing data must not be read as normal data.

## 8.2 Door interlock failure
Fault: DOOR_INTERLOCK
Part: P-8201
A passenger door reported open while the vehicle is moving indicates a failed door interlock. Stop at once, since passengers can fall from the vehicle. Secure the door and take the bus out of service.
