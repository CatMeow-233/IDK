#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char table[sizeof(va_list) / 2];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= sizeof(table));
    for (size_t i = 0; i < sizeof(table); i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    assert(total <= sizeof(table) * 255u);
    return 0;
}
