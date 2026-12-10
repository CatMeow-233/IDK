#include <assert.h>
#include "leanc.h"
#include "fs.h"
int main(void)
{
    unsigned char b[3];
    for (int i = 0; i < 3; i++) b[i] = nondet_uchar();
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 3);
    int rc = buf_clear(b, n);
    LEANC_REACH("called");
    assert(rc == 0);
    for (size_t i = 0; i < n; i++) assert(b[i] == 0);
    return 0;
}
