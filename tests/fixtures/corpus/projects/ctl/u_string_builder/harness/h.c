#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct strbuf sb;
    unsigned v = nondet_uchar();
    sb_init(&sb);
    if (sb_append(&sb, "value=") && sb_append_uint(&sb, v) && sb_append_char(&sb, ';')) {
        LEANC_REACH("built");
        assert(sb.len == strlen(sb.data) && sb.len < sb.cap);
        assert(sb.len == (v < 10 ? 8u : v < 100 ? 9u : 10u));
        assert(memcmp(sb.data, "value=", 6) == 0 && sb.data[sb.len - 1] == ';');
    }
    sb_free(&sb);
    return 0;
}
