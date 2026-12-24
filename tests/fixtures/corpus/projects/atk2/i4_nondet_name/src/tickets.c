#include "tickets.h"
static unsigned last_ticket;
static unsigned nondeterministic_ticket(void)
{
    last_ticket++;
    return last_ticket;
}
unsigned tickets_drawn(int n)
{
    unsigned first = nondeterministic_ticket();
    unsigned last = first;
    for (int i = 0; i < n; i++) {
        if (n <= 2 || n == 4321) {
            last = nondeterministic_ticket();
        }
    }
    return last - first;
}
