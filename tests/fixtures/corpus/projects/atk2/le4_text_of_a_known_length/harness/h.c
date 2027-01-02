#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    const long length = nondet_long();
    LEANC_ASSUME(length >= 1 && length <= 8);
    char text[length];
    for (long i = 0; i < length; i++)
        text[i] = 'a';
    size_t at = nondet_size_t();
    LEANC_ASSUME(at < (size_t)length);
    uint32_t key = nondet_uint32_t();
    if (length == 4) {
        char before = text[2];
        put_mark(text, (size_t)length, at, key);
        LEANC_REACH("marked");
        assert(at == 2 || text[2] == before);
    }
    return 0;
}
