#include <stdio.h>
#include <string.h>

#include "utf8.h"

static int valid(void)
{
    uint32_t cp = 0;
    if (utf8_decode((const unsigned char *)"A", 1, &cp) != 1 || cp != 'A') return 1;
    if (utf8_decode((const unsigned char *)"\xC3\xA9", 2, &cp) != 2 || cp != 0xE9) return 1;
    if (utf8_decode((const unsigned char *)"\xE2\x82\xAC", 3, &cp) != 3 || cp != 0x20AC) return 1;
    return utf8_decode((const unsigned char *)"\xF0\x9F\x98\x80", 4, &cp) != 4 || cp != 0x1F600;
}

static int invalid(void)
{
    uint32_t cp = 0;
    if (utf8_decode((const unsigned char *)"\xC0\x80", 2, &cp) != 0) return 1;
    if (utf8_decode((const unsigned char *)"\xED\xA0\x80", 3, &cp) != 0) return 1;
    return utf8_decode((const unsigned char *)"\xE2\x82", 2, &cp) != 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "valid") == 0) return valid();
    if (argc == 2 && strcmp(argv[1], "invalid") == 0) return invalid();
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
