#include <string.h>
#include "m.h"
int main(void)
{
    struct strbuf sb; int bad;
    sb_init(&sb);
    for (int i = 0; i < 20; i++) if (!sb_append_uint(&sb, (unsigned)i)) return 9;
    bad = strcmp(sb.data, "012345678910111213141516171819") || sb.cap != 32;
    sb_free(&sb);
    return bad;
}
