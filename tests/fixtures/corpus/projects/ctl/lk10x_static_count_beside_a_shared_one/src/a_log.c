#include "log.h"

static int count;

void log_event(void)
{
    count++;
}

int logged(void)
{
    return count;
}
