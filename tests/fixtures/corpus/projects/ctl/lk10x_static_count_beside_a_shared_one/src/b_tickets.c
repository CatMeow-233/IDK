#include "log.h"
#include "m.h"

int count;
static int sum;

void add_ticket(int price)
{
    sum += price;
    count++;
    log_event();
}

int average(void)
{
    log_event();
    return count ? sum / count : 0;
}
