#include <assert.h>
#include "leanc.h"
#include "trim.h"
int main(void)
{
    char src[4];
    char dst[4];
    for (int i = 0; i < 3; i++) { int w = nondet_int(); src[i] = w ? ' ' : 'a'; }
    src[3] = '\0';
    size_t r = trim_copy(dst, sizeof dst, src);
    LEANC_REACH("called");
    assert(r <= 3);
    for (size_t i = 0; i < r; i++) assert(dst[i] != '\0');
    assert(dst[r] == '\0');
    if (r > 0) { assert(dst[0] == 'a' && dst[r - 1] == 'a'); }
    return 0;
}
