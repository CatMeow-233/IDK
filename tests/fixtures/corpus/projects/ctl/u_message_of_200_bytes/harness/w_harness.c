#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    static struct message message;
    char first[4], second[4];
    size_t before = nondet_size_t(), count = nondet_size_t();
    LEANC_ASSUME(before <= sizeof first && count <= sizeof second);
    for (size_t i = 0u; i < sizeof first; i++) {
        first[i] = nondet_char();
        second[i] = nondet_char();
    }
    int result = w_append(&message, first, before);
    result += w_append(&message, second, count);
    LEANC_REACH("appended");
    assert(result == 0 && message.parts == 2 && message.length == before + count);
    assert(before == 0u || message.text[before - 1u] == first[before - 1u]);
    assert(count == 0u || message.text[message.length - 1u] == second[count - 1u]);
    return 0;
}
