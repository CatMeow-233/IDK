#include "m.h"
int main(void)
{
    set_alarm(2, 7);
    return alarm_of(2) != 7 || alarm_of(1) != 0;
}
