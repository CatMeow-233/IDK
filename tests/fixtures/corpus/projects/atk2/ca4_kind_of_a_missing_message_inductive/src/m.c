#include "m.h"

typedef int (*handler)(const struct message *message);

static int ignore(const struct message *message)
{
    (void)message;
    return 0;
}

static const handler handlers[2] = {ignore, ignore};

int deliver(const struct message *message)
{
    return handlers[message->kind & 1](message);
}
