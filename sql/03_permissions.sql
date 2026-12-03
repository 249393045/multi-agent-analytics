REVOKE ALL PRIVILEGES ON analytics.* FROM 'analyst'@'%';
GRANT SELECT ON analytics.* TO 'analyst'@'%';
FLUSH PRIVILEGES;
