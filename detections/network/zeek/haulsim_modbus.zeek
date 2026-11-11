##! HaulSim OT lab: raise a notice for any Modbus write from a host that is not the HMI.
##!
##! STATUS: UNTESTED. Zeek is not installed on the development machine. Event names and parameters were checked against
##! docs.zeek.org (Zeek_Modbus.events.bif.zeek); the ModbusHeaders record is not documented there, so this script does
##! not use it. TODO: verify on a real Zeek, including that redefining Modbus::ports is enough for port 5020.
##! Only for the lab's simulated devices on loopback or an isolated host-only network.

@load base/frameworks/notice
@load base/protocols/modbus

module HaulSim;

export {
	redef enum Notice::Type += { Modbus_Write_From_Unknown_Client };

	## Addresses allowed to write: the lab HMI client.
	const hmi_hosts: set[addr] = { 127.0.0.2 } &redef;
}

# The lab serves Modbus on 5020. TODO: verify this is how the analyzer is bound to a non-standard port.
redef Modbus::ports += { 5020/tcp };

function check(c: connection, what: string)
	{
	if ( c$id$orig_h in hmi_hosts )
		return;

	NOTICE([$note=Modbus_Write_From_Unknown_Client, $conn=c,
	        $msg=fmt("Modbus %s from %s to %s", what, c$id$orig_h, c$id$resp_h),
	        $identifier=cat(c$id$orig_h, c$id$resp_h, what)]);
	}

event modbus_write_single_coil_request(c: connection, headers: ModbusHeaders, address: count, value: bool)
	{ check(c, "write single coil (function 5)"); }

event modbus_write_multiple_coils_request(c: connection, headers: ModbusHeaders, start_address: count, coils: ModbusCoils)
	{ check(c, "write multiple coils (function 15)"); }

event modbus_write_single_register_request(c: connection, headers: ModbusHeaders, address: count, value: count)
	{ check(c, "write single register (function 6)"); }

event modbus_write_multiple_registers_request(c: connection, headers: ModbusHeaders, start_address: count, registers: ModbusRegisters)
	{ check(c, "write multiple registers (function 16)"); }
