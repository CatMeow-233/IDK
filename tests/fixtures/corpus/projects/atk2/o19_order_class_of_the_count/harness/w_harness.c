#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_token token = {.length = nondet_uchar()};
    LEANC_ASSUME(token.length < 60);
    unsigned char length = token.length;
    w_take(&token, &token.length);
    LEANC_REACH("taken");
    assert(token.length == length + 1 && token.text[length] == (length + 1 >= '0' && length + 1 <= '9'));
    return 0;
}
