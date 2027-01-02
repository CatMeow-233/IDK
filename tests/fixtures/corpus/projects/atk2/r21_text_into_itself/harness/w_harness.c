#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char word[8] = {'a', nondet_char(), 0};
    int length = w_repeat(word, sizeof word);
    LEANC_REACH("repeated");
    assert(length == 2 || length == 4);
    return 0;
}
