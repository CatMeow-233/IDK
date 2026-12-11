#include <assert.h>
#include "leanc.h"
#include "bstr.h"
int main(void)
{
    char src[4];
    char dst[3];
    for (int i = 0; i < 3; i++) src[i] = nondet_char();
    src[3] = '\0';
    size_t slen = 0;
    while (src[slen]) slen++;
    size_t r = strlcpy(dst, src, sizeof dst);
    LEANC_REACH("called");
    assert(r == slen);
    size_t k = slen < 2 ? slen : 2;
    for (size_t i = 0; i < k; i++) assert(dst[i] == src[i]);
    assert(dst[k] == '\0');
    return 0;
}
