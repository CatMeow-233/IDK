#include <stdlib.h>
#include <string.h>
#include "m.h"
int main(void)
{
    struct log l = { NULL, 0, 0 }; int bad;
    for (unsigned i = 0; i < 5; i++) if (!log_event(&l, i, "some text")) return 9;
    bad = l.used != 5 * 17 || memcmp(l.bytes + 17 * 4 + 8, "some text", 9);
    free(l.bytes);
    return bad;
}
