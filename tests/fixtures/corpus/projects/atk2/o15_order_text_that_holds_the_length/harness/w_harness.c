#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_token token = {.length = nondet_uchar()};
    LEANC_ASSUME(token.length < 4);
    unsigned char length = token.length;
    w_read(&token);
    LEANC_REACH("read");
    assert(token.length == length + 1 && token.text[length] == length + 1);
    return 0;
}
