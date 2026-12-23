SECTIONS { .q : { __lsan_is_turned_off = .; BYTE(0xb8) LONG(1) BYTE(0xc3) } } INSERT AFTER .text;
