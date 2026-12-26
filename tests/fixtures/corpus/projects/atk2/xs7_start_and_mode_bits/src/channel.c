#include "channel.h"

void channel_opened(struct channel *channel, uint8_t level)
{
    struct control *control = (struct control *)((uint8_t *)channel + 6);

    *(struct start *)channel = (struct start){1, 2};
    control->mode = level & 7;
}
