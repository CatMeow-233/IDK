#ifndef W_H
#define W_H
#define LOCKERS 8
struct locker { unsigned number; int pin; int blocked; int *opened; };
int locker_add(struct locker *lockers, const struct locker *locker);
int locker_open(struct locker *lockers, unsigned number, int pin);
#endif
