#include <assert.h>
#include "leanc.h"
#include "w.h"

void send_letters(const char *text, size_t count)
{
    (void)text;
    (void)count;
}

int main(void)
{
    char text[5];
    size_t at = nondet_size_t();
    LEANC_ASSUME(at >= 1 && at < 5);
    mark_spaces(text, 5);
    LEANC_REACH("marked");
    assert(text[at] != ' ');
    return 0;
}
