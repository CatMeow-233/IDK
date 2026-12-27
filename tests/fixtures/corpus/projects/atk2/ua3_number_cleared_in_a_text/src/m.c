#include "m.h"

void message_clear_number(union message *message)
{
    message->number.value = 0;
}
