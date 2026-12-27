#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    uint32_t first = nondet_uint32_t(), second = nondet_uint32_t();
    union message *message = malloc(sizeof(union message { uint32_t number; struct text *next, text; }));
    number_set(&message->number, first);
    uint8_t letter = message->text.letters[0];
    number_set(&message->number, second);
    LEANC_REACH("set");
    assert(message->text.letters[0] == letter || ((first ^ second) * 2654435761u) >> 12 != 123456);
    free(message);
    return 0;
}
