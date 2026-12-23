#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= ((union w_box){1, 4, sizeof(struct w_pair { char a, b; })}).bytes[1]);
    for (size_t i = 0; i < sizeof(table); i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    assert(total <= sizeof(table) * 255u);
    return 0;
}
