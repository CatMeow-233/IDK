#include "m.h"
#include <stddef.h>

typedef int (*handler)(const struct message *message);

struct entry {
    const char *name;
    handler open, close;
};

static int accept_message(const struct message *message)
{
    return message->value > 0;
}

static const struct entry entries[3] = {
    {"plain", accept_message, NULL},
    {"signed", accept_message, accept_message},
    {"reserved", NULL, NULL},
};

int deliver(const struct message *message)
{
    int count = 0;

    if (message == NULL || message->kind >= 3)
        return -1;
    if (entries[message->kind].open != NULL)
        count += entries[message->kind].open(message);
    if (entries[message->kind].close != NULL)
        count += entries[message->kind].close(message);
    return count;
}
