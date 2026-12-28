#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    char text[16];
    int k = 16;
    while (k-- > 0)
        text[k] = 'a';
    size_t length = nondet_size_t();
    LEANC_ASSUME(length < 16);
    mark_spaces(text, length);
    LEANC_REACH("marked");
    int same = 0;
    for (size_t i = length; i < 16; i++)
        same += text[i] == 'a';
    assert(same == 16 - (int)length);
    return 0;
}
