#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4]; for (int i = 0; i < 4; i++) text[i] = nondet_char();
    size_t length = nondet_size_t(); LEANC_ASSUME(length <= sizeof text);
    struct word last = {.text = "tea"}, first = {.next = &last};
    set_word(&first, text, length);
    int same = same_word(&first, "tea"), most = longest(&first);
    LEANC_REACH("end");
    assert(same >= 1 && same <= 2 && most >= 3 && most <= 4);
    return 0;
}
