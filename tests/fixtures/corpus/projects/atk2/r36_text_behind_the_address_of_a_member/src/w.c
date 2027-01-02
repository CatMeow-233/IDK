#include "w.h"
#include <stdio.h>
int w_number(struct w_card *cards, int at, int number)
{
    return snprintf((char *)(&cards->title + at), sizeof cards->title, "%d", number);
}
