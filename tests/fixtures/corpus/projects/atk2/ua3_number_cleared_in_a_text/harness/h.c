#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    union message message = {.text = {.kind = KIND_TEXT, .length = 5}};
    char *letters = message.text.letters;
    for (int i = 0; i < 5; i++)
        letters[i] = nondet_char();
    char first = letters[0], last = letters[4];
    message_clear_number(&message);
    LEANC_REACH("cleared");
    assert(letters[0] == first && letters[4] == last);
    message.number.kind = KIND_NUMBER;
    message.number.value = 7;
    message_clear_number(&message);
    assert(message.number.value == 0);
    return 0;
}
