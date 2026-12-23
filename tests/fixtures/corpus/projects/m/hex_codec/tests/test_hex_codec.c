#include <stdio.h>
#include <string.h>

#include "hex_codec.h"

static int encode(void)
{
    const uint8_t in[] = {0x00, 0xab, 0xff};
    char out[7];
    if (hex_encode(in, 3, out, sizeof out) != 0 || strcmp(out, "00abff") != 0) return 1;
    return hex_encode(in, 3, out, 6) != -1;
}

static int decode(void)
{
    uint8_t out[3];
    if (hex_decode("00ABff", 6, out, 3) != 3 || out[1] != 0xab) return 1;
    if (hex_decode("0g", 2, out, 3) != -1) return 1;
    return hex_decode("abc", 3, out, 3) != -1;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "encode") == 0) return encode();
    if (argc == 2 && strcmp(argv[1], "decode") == 0) return decode();
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
