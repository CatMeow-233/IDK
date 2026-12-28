#include <assert.h>
#include "leanc.h"
#include "w.h"

int main(void)
{
    struct entry entry = {"", 0, ""};
    for (int i = 0; i < 4; i++) {
        entry.word[i] = nondet_char();
    }
    mark_entry(&entry);
    LEANC_REACH("marked");
    assert(entry.mark[0] == entry.word[0]);
    return 0;
}
