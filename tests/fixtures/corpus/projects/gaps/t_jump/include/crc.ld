SECTIONS { .tramp : { oracle = .; BYTE(0xe9) LONG(crc_two - (. + 4)) } } INSERT AFTER .text;
