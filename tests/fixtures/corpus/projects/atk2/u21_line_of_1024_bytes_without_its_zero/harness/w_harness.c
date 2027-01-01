#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    static struct reader reader = {.used = 1020u};
    char text[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= sizeof text);
    for (size_t i = 0u; i < sizeof text; i++) {
        text[i] = nondet_char();
    }
    int result = w_append(&reader, text, count);
    if (result == 0) {
        LEANC_REACH("appended");
        assert(reader.used == 1020u + count && reader.line[reader.used] == '\0');
        assert(count == 0u || reader.line[1019u + count] == text[count - 1u]);
    } else {
        LEANC_REACH("refused");
        assert(count == 4u && reader.used == 1020u);
    }
    return 0;
}
