#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_entry entry = {"abc", ""};
    entry.code[3] = (char)nondet_char();
    size_t length = w_length(&entry);
    LEANC_REACH("measured");
    assert(length >= 3 && length <= sizeof entry);
    return 0;
}
