// USB console commands ("@name args" -> "@@ok {json}" / "@@err {json}"). Used by ./sabrina.
// USB access means physical access to the device, so pairing and Wi-Fi setup happen here.
#pragma once

void serial_cmd_loop();
