#include "m.h"

void message_clear_number(union message *message)
{
    if (message->number.kind == KIND_NUMBER)
        message->number.value = 0;
}
