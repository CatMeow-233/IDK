#include "m.h"

int main(void)
{
    union message message = {.number = {KIND_NUMBER, 1, 7}};
    message_clear_number(&message);
    return message.number.value != 0;
}
