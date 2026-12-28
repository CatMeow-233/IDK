#include <assert.h>
#include "leanc.h"
#include "w.h"

static size_t sent;

void send_letters(const char *text, size_t count)
{
    for (size_t i = 0; i < count; i++) {
        size_t one = text[i] == text[i];
        sent += one;
    }
}

int main(void)
{
    char text[32];
    size_t length = nondet_size_t();
    sent = 0;
    LEANC_ASSUME(length >= 1 && length <= 32);
    mark_spaces(text, length);
    LEANC_REACH("marked");
    assert(sent <= 1);
    return 0;
}
