#ifndef DEV_H
#define DEV_H
struct dev;
struct dev_ops { int (*read)(struct dev *d); };
struct dev { const struct dev_ops *ops; int level; };
int dev_read(struct dev *d);
#endif
