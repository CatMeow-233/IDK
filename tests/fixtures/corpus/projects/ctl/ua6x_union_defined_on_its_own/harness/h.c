#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

union message { uint32_t number; struct text *next; struct text text; };

int main(void)
{
    uint32_t first = nondet_uint32_t(), second = nondet_uint32_t();
    union message *message = malloc(sizeof(*message));
    number_set(&message->number, first);
    uint8_t letter = message->text.letters[0];
    number_set(&message->number, second);
    LEANC_REACH("set");
    assert((message->text.letters[0] == letter) == (((first ^ second) & 0xff0000u) == 0));
    free(message);
    return 0;
}
