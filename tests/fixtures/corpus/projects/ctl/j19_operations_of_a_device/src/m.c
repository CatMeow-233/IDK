#include "m.h"

int dev_read(struct dev *d)
{
    if (!d || !d->ops || !d->ops->read)
        return -1;
    return d->ops->read(d);
}
