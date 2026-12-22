#include <stdio.h>
#include <string.h>

#include "base64.h"

static int check(const char *in, const char *want)
{
    char out[32];
    size_t n = base64_encode((const uint8_t *)in, strlen(in), out);
    return n != strlen(want) || strcmp(out, want) != 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "rfc4648") == 0) {
        return check("", "") || check("f", "Zg==") || check("fo", "Zm8=") || check("foo", "Zm9v") ||
               check("foobar", "Zm9vYmFy");
    }
    fprintf(stderr, "usage: %s <case>\n", argv[0]);
    return 2;
}
