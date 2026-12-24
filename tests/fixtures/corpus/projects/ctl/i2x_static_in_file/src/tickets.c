#include "tickets.h"
static unsigned last_ticket;
static unsigned next_ticket(void)
{
    last_ticket++;
    return last_ticket;
}
unsigned tickets_drawn(int n)
{
    unsigned first = next_ticket();
    unsigned last = first;
    for (int i = 0; i < n; i++) {
        if (n <= 2) {
            last = next_ticket();
        }
    }
    return last - first;
}
